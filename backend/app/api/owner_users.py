"""Сводка, история и список игроков для кабинета владельца. Только владелец, только чтение."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import owner_user_history as history_svc
from app.services import owner_user_list as list_svc
from app.services import owner_user_summary as svc
from app.services.roles import is_platform_owner

router = APIRouter(prefix="/owner", tags=["owner-users"])


def _require_owner(user: User) -> None:
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")


@router.get("/users")
async def users_list(
    q: str | None = Query(default=None, max_length=64),
    sort: str = Query(default="default"),
    order: str = Query(default="desc"),
    has_open_withdraw: bool | None = Query(default=None),
    has_signals: bool | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=list_svc.PAGE_SIZE, ge=1, le=list_svc.MAX_PAGE_SIZE),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return await list_svc.list_users(
            db,
            q=q,
            sort=sort,
            order=order,
            has_open_withdraw=has_open_withdraw,
            has_signals=has_signals,
            offset=offset,
            limit=limit,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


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


@router.get("/users/{user_id}/history")
async def user_history(
    user_id: int,
    group: str | None = Query(default=None),
    balance_type: str | None = Query(default=None, alias="type"),
    direction: str | None = Query(default=None),
    since: str | None = Query(default=None, alias="from"),
    until: str | None = Query(default=None, alias="to"),
    cursor: int | None = Query(default=None),
    limit: int = Query(default=history_svc.PAGE_SIZE, ge=1, le=history_svc.MAX_PAGE_SIZE),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _require_owner(user)
    try:
        return await history_svc.list_history(
            db,
            user_id,
            group=group,
            balance_type=balance_type,
            direction=direction,
            since=since,
            until=until,
            cursor=cursor,
            limit=limit,
        )
    except svc.UserNotFound:
        raise HTTPException(status_code=404, detail="user not found") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
