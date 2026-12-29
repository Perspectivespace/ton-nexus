"""Сводка игрока для кабинета владельца. Только владелец, только чтение."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import owner_user_summary as svc
from app.services.roles import is_platform_owner

router = APIRouter(prefix="/owner", tags=["owner-users"])


def _require_owner(user: User) -> None:
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")


@router.get("/users/{user_id}/summary")
async def user_summary(
    user_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return await svc.build_summary(db, user_id)
    except svc.UserNotFound:
        raise HTTPException(status_code=404, detail="user not found") from None
