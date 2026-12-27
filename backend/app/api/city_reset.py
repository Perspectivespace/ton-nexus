"""Полный сброс города и чеклист владельца перед запуском."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import city_reset as reset_svc
from app.services import launch_checklist as checklist_svc
from app.services.city_reset import CityResetError
from app.services.launch_checklist import LaunchChecklistError
from app.services.roles import can_deploy, is_platform_owner

router = APIRouter(tags=["city-reset"])


class ResetBody(BaseModel):
    phrase: str = ""
    confirmed: bool = False


class ManualBody(BaseModel):
    manual: dict[str, bool] = Field(default_factory=dict)


def require_deployer(user: User = Depends(get_current_user)) -> User:
    if not can_deploy(user):
        raise HTTPException(status_code=403, detail="deployers only")
    return user


def require_owner_or_deployer(user: User = Depends(get_current_user)) -> User:
    if not (is_platform_owner(user) or can_deploy(user)):
        raise HTTPException(status_code=403, detail="owner or deployer only")
    return user


def require_owner(user: User = Depends(get_current_user)) -> User:
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")
    return user


@router.get("/admin/city-reset/preview")
async def reset_preview(
    user: User = Depends(require_deployer),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await reset_svc.preview(db)


@router.post("/admin/city-reset")
async def reset_city(
    body: ResetBody,
    user: User = Depends(require_deployer),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        result = await reset_svc.execute(db, user_id=user.id, phrase=body.phrase, confirmed=body.confirmed)
    except CityResetError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await db.commit()
    return result


@router.get("/admin/launch-checklist")
async def get_checklist(
    user: User = Depends(require_owner_or_deployer),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await checklist_svc.view(db, can_edit=is_platform_owner(user))


@router.put("/admin/launch-checklist")
async def put_checklist(
    body: ManualBody,
    user: User = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        await checklist_svc.set_manual(db, body.manual)
    except LaunchChecklistError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await db.commit()
    return await checklist_svc.view(db, can_edit=True)


@router.post("/admin/launch-checklist/close")
async def close_checklist(
    user: User = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        await checklist_svc.close(db)
    except LaunchChecklistError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await db.commit()
    return await checklist_svc.view(db, can_edit=True)
