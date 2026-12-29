"""User upsert from Telegram + ensure miner slot."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.miner import Miner
from app.models.user import User
from app.services.referrals import bind_new_user


def _touch_profile(
    user: User,
    *,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
    now: datetime,
) -> None:
    user.username = username
    user.first_name = first_name
    user.last_name = last_name
    if language_code:
        user.language_code = language_code
    user.last_seen_at = now


async def _load_user(session: AsyncSession, telegram_id: int) -> User | None:
    return await session.scalar(
        select(User).where(User.telegram_id == telegram_id).execution_options(populate_existing=True)
    )


async def ensure_miner(session: AsyncSession, user_id: int) -> Miner:
    """Строка майнера одна на игрока. Параллельный INSERT ловим и перечитываем."""
    miner = await session.scalar(select(Miner).where(Miner.user_id == user_id))
    if miner:
        return miner
    try:
        async with session.begin_nested():
            miner = Miner(user_id=user_id)
            session.add(miner)
            await session.flush()
        return miner
    except IntegrityError:
        miner = await session.scalar(
            select(Miner).where(Miner.user_id == user_id).execution_options(populate_existing=True)
        )
        if miner is None:
            raise
        return miner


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
    """Найти игрока или создать. Параллельные первые запросы одного telegram_id не дают 500.

    Фронт при входе одновременно зовёт /me, /miner и /daily/status: все три проходят сюда.
    Проигравший INSERT ловит unique telegram_id, перечитывает строку и обновляет профиль.
    Реферал пишется только у того запроса, который сам создал учётку. Клиент шлёт код
    на каждом запросе, поэтому победитель гонки его тоже видит. Старого игрока не привязываем.
    """
    now = datetime.now(timezone.utc)
    user = await _load_user(session, telegram_id)
    created = False
    raced = False

    if user is None:
        try:
            async with session.begin_nested():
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
            created = True
        except IntegrityError:
            user = await _load_user(session, telegram_id)
            if user is None:
                raise
            raced = True

    if not created:
        _touch_profile(
            user,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
            now=now,
        )
        await session.flush()

    # Майнер — только у новой учётки и у проигравшего гонку первого входа.
    # Старому игроку без строки майнера её здесь не создаём: иначе /me внезапно
    # открывает достижение «майнер 5». Дыру на GET /miner закрывает сам эндпоинт.
    if created or raced:
        await ensure_miner(session, user.id)
    if created:
        await bind_new_user(session, user, ref_code)
    return user
