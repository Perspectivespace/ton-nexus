"""FastAPI dependencies."""

from __future__ import annotations

import secrets

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.telegram_auth import TelegramAuthError, validate_init_data
from app.db.session import get_db
from app.models.user import User
from app.services.referrals import pick_ref_code
from app.services.users import get_or_create_user


async def get_current_user(
    x_telegram_init_data: str | None = Header(default=None, alias="X-Telegram-Init-Data"),
    x_referral_code: str | None = Header(default=None, alias="X-Referral-Code"),
    ref_code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not x_telegram_init_data:
        if settings.debug:
            x_telegram_init_data = f"dev:{settings.dev_telegram_id}"
        else:
            raise HTTPException(status_code=401, detail="Missing X-Telegram-Init-Data")

    if settings.debug and x_telegram_init_data.startswith("dev:"):
        try:
            telegram_id = int(x_telegram_init_data.split(":", 1)[1].strip())
        except ValueError as e:
            raise HTTPException(status_code=401, detail="bad dev auth") from e
        user = await get_or_create_user(
            db,
            telegram_id=telegram_id,
            username="dev_user",
            first_name="Dev",
            last_name="Local",
            language_code="ru",
            ref_code=pick_ref_code(x_referral_code, ref_code),
        )
        if user.is_banned:
            raise HTTPException(status_code=403, detail="Banned")
        await db.commit()
        await db.refresh(user)
        return user

    try:
        data = validate_init_data(x_telegram_init_data)
    except TelegramAuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e

    tg = data["user"]
    user = await get_or_create_user(
        db,
        telegram_id=int(tg["id"]),
        username=tg.get("username"),
        first_name=tg.get("first_name"),
        last_name=tg.get("last_name"),
        language_code=tg.get("language_code"),
        ref_code=pick_ref_code(data.get("start_param"), x_referral_code, ref_code),
    )
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Banned")
    await db.commit()
    await db.refresh(user)
    return user


def require_bot(x_bot_token: str | None = Header(default=None, alias="X-Bot-Token")) -> None:
    """Внутренние эндпоинты бота: заголовок X-Bot-Token должен совпадать с TELEGRAM_BOT_TOKEN.

    Отдельного секрета в репозитории нет — бот и API уже делят один токен. Без токена в настройках
    отвечаем 503, чтобы локальная среда без бота не путалась с ошибкой авторизации.
    """
    expected = (settings.telegram_bot_token or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="bot token not configured")
    given = (x_bot_token or "").strip()
    if len(given) != len(expected) or not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="bot auth required")

