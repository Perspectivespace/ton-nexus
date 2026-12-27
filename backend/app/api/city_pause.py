"""Статус и переключение паузы города."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import city_pause as cp
from app.services.city_pause import CityPauseError

router = APIRouter(prefix="/city-pause", tags=["city-pause"])


class CityPauseOut(BaseModel):
    paused: bool
    reason: str = ""
    can_toggle: bool = False


class CityPauseIn(BaseModel):
    paused: bool
    reason: str = ""


def _out(state: dict, user: User) -> CityPauseOut:
    return CityPauseOut(
        paused=bool(state.get("paused")),
        reason=str(state.get("reason") or ""),
        can_toggle=cp.can_toggle(user),
    )


@router.get("", response_model=CityPauseOut)
async def get_city_pause(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Текущий статус паузы. Открыт при паузе: по нему фронт рисует заглушку."""
    state = await cp.load(db)
    return _out(state, user)


@router.put("", response_model=CityPauseOut)
async def put_city_pause(
    body: CityPauseIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Переключить паузу. Только владелец и деплоер; админ, амбассадор и игрок — 403."""
    if not cp.can_toggle(user):
        raise HTTPException(status_code=403, detail="city pause: owner or deployer only")
    try:
        state = await cp.save(db, paused=body.paused, reason=body.reason, user_id=user.id)
    except CityPauseError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await db.commit()
    return _out(state, user)
