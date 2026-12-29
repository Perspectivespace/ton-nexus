"""Релизы для игрока: текущая карточка «Что нового» и история. Без sha, репо и PR."""

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.i18n import user_lang
from app.core.messages import request_lang
from app.db.session import get_db
from app.models.user import User
from app.services import releases as rel

router = APIRouter(prefix="/releases", tags=["releases"])


def _lang(user: User, x_lang: str | None) -> str:
    return request_lang(x_lang) or user_lang(user)


@router.get("/current")
async def current_release(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_lang: str | None = Header(default=None, alias="X-Lang"),
):
    await rel.catch_up_from_deploy(db)
    row = await rel.latest(db)
    lang = _lang(user, x_lang)
    if row is None:
        return {"release": None}
    view = rel.player_view(row, lang)
    latest_number = row.number
    return {"release": view, "latest_number": latest_number}


@router.get("/history")
async def release_history(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_lang: str | None = Header(default=None, alias="X-Lang"),
):
    await rel.catch_up_from_deploy(db)
    lang = _lang(user, x_lang)
    items = []
    for row in await rel.list_with_notes(db):
        view = rel.player_view(row, lang)
        if view:
            items.append(view)
    return {"items": items}
