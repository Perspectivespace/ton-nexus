"""Deploy from Telegram: deployers only (users.is_deployer or TELEGRAM_DEPLOYER_IDS).

POST only queues a request; the root-owned runner on the server does the work.
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import deploy as svc
from app.services import releases as rel
from app.services.roles import can_deploy, env_deployer_ids

router = APIRouter(prefix="/admin/deploy", tags=["deploy"])


def require_deployer(user: User = Depends(get_current_user)) -> User:
    if not can_deploy(user):
        raise HTTPException(status_code=403, detail="deployers only")
    return user


class DeployBody(BaseModel):
    target: Literal["test", "prod"] = "test"
    force: bool = False


class ReleaseNotesBody(BaseModel):
    notes_ru: str = ""
    notes_en: str = ""


class DeployerOut(BaseModel):
    telegram_id: int
    username: str | None
    first_name: str | None
    from_env: bool = False


@router.get("/overview")
async def overview(
    target: Literal["test"] = "test",
    refresh: bool = False,
    user: User = Depends(require_deployer),
) -> dict[str, Any]:
    installed = svc.runner_installed()
    deployed = svc.public_deployed(svc.deployed_info(target))
    gh = svc.public_github(await svc.latest_vs_deployed(deployed.get("commit"), refresh=refresh))
    jobs = svc.list_jobs(limit=1) if installed else []
    last = svc.public_job(jobs[0]) if jobs else None
    active = svc.public_job(svc.active_job(target)) if installed else None
    return {
        "target": target,
        "runner_installed": installed,
        "deployed": deployed,
        **gh,
        "active": active,
        "last": last,
        "can_manage_deployers": True,  # require_deployer: управляют все деплойеры
    }


@router.post("", status_code=202)
async def request_deploy(body: DeployBody, user: User = Depends(require_deployer)) -> dict[str, Any]:
    if body.target not in svc.TARGETS:
        raise HTTPException(status_code=400, detail="Прод ещё не настроен — пока доступен только test")
    if not svc.runner_installed():
        raise HTTPException(
            status_code=503,
            detail="Deploy runner не установлен на сервере (scripts/install-deploy-runner.sh)",
        )
    active = svc.active_job(body.target)
    if active:
        raise HTTPException(status_code=409, detail=f"Деплой уже идёт: {active['id']}")
    name = user.username or user.first_name or str(user.telegram_id)
    try:
        return svc.create_request(body.target, body.force, user.telegram_id, name)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"не удалось поставить в очередь: {e}") from e


@router.get("/jobs")
async def jobs(
    limit: int = Query(default=10, ge=1, le=50),
    user: User = Depends(require_deployer),
) -> list[dict[str, Any]]:
    return [svc.public_job(j) for j in svc.list_jobs(limit=limit)]


@router.get("/jobs/{job_id}")
async def job(
    job_id: str,
    lines: int = Query(default=200, ge=10, le=1000),
    user: User = Depends(require_deployer),
) -> dict[str, Any]:
    data = svc.read_job(job_id)
    if not data:
        raise HTTPException(status_code=404, detail="job not found")
    return {**svc.public_job(data), "log_tail": svc.log_tail(job_id, lines)}


@router.get("/deployers", response_model=list[DeployerOut])
async def deployers(
    user: User = Depends(require_deployer),
    db: AsyncSession = Depends(get_db),
):
    """Все деплойеры: из настроек сервера (сначала, снять нельзя) и назначенные в приложении."""
    env_ids = env_deployer_ids()
    q = select(User).where(User.is_deployer.is_(True) | User.telegram_id.in_(env_ids)).order_by(User.id)
    known = {u.telegram_id: u for u in (await db.scalars(q)).all()}
    out = [
        DeployerOut(
            telegram_id=tg,
            username=known[tg].username if tg in known else None,
            first_name=known[tg].first_name if tg in known else None,
            from_env=True,
        )
        for tg in sorted(env_ids)
    ]
    out += [
        DeployerOut(telegram_id=u.telegram_id, username=u.username, first_name=u.first_name)
        for u in known.values()
        if u.telegram_id not in env_ids
    ]
    return out


@router.get("/release-notes")
async def get_release_notes(
    user: User = Depends(require_deployer),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await rel.catch_up_from_deploy(db)
    pending = await rel.load_pending_notes(db)
    last = await rel.latest(db)
    return {
        **pending,
        "last": rel.deployer_view(last) if last else None,
    }


@router.put("/release-notes")
async def put_release_notes(
    body: ReleaseNotesBody,
    user: User = Depends(require_deployer),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    return await rel.save_pending_notes(db, body.notes_ru, body.notes_en)
