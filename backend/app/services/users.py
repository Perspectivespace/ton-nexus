"""User upsert from Telegram + ensure miner slot."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.miner import Miner
from app.models.user import User
from app.services.referrals import bind_new_user


async def get_or_create_user(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    language_code: str | None = None,
    ref_code: str | None = None,
) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if user:
        user.username = username
        user.first_name = first_name
        user.last_name = last_name
        if language_code:
            user.language_code = language_code
        user.last_seen_at = now
        await session.flush()
        return user

    user = User(
        telegram_id=telegram_id,
        username=username,
        first_name=first_name,
        last_name=last_name,
        language_code=language_code,
        last_seen_at=now,
    )
    session.add(user)
    await session.flush()

    session.add(Miner(user_id=user.id))
    await session.flush()
    await bind_new_user(session, user, ref_code)
    return user
