"""Реферальная сводка игрока."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services.referrals import summary_for

router = APIRouter(prefix="/referrals", tags=["referrals"])


@router.get("")
async def referrals_me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Код приглашения, текущая награда и список приглашённых с прогрессом до целевого уровня."""
    return await summary_for(db, user)
