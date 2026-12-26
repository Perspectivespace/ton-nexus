"""Маршрутизация уведомлений закрытого чата по темам форума.

Четыре раздела: tickets / reports / withdraws / alerts.
Ручной id из .env имеет приоритет. Иначе бот создаёт тему через createForumTopic
и хранит message_thread_id в economy_settings.support_chat_topics без новой миграции.
Если тему создать нельзя — отправка в # General, ответ игроку или админу не ломается.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.economy import EconomySetting
from app.services import tg_notify

log = logging.getLogger(__name__)

STORE_KEY = "support_chat_topics"

SECTIONS: dict[str, tuple[str, str]] = {
    "tickets": ("Тикеты", "support_topic_tickets"),
    "reports": ("Жалобы", "support_topic_reports"),
    "withdraws": ("Выводы", "support_topic_withdraws"),
    "alerts": ("Алерты", "support_topic_alerts"),
}

SendFn = Callable[[int | None], Awaitable[int | None]]

_locks: dict[str, asyncio.Lock] = {}
_cache_chat_id: int | None = None
_cache_topics: dict[str, int] = {}


def reset() -> None:
    """Сброс кеша и блокировок. Для тестов."""
    global _cache_chat_id, _cache_topics
    _locks.clear()
    _cache_chat_id = None
    _cache_topics = {}


def topic_name(section: str) -> str:
    return SECTIONS[section][0]


def manual_topic_id(section: str) -> int | None:
    attr = SECTIONS[section][1]
    raw = getattr(settings, attr, None)
    try:
        n = int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _lock_for(section: str) -> asyncio.Lock:
    lock = _locks.get(section)
    if lock is None:
        lock = asyncio.Lock()
        _locks[section] = lock
    return lock


def _parse_store(raw: object, chat_id: int) -> dict[str, int]:
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(data, dict):
        return {}
    try:
        stored_chat = int(data.get("chat_id"))
    except (TypeError, ValueError):
        return {}
    if stored_chat != int(chat_id):
        return {}
    topics = data.get("topics")
    if not isinstance(topics, dict):
        return {}
    out: dict[str, int] = {}
    for key in SECTIONS:
        try:
            n = int(topics.get(key))
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[key] = n
    return out


@asynccontextmanager
async def _session(db: AsyncSession | None):
    if db is not None:
        yield db, False
        return
    from app.db.session import SessionLocal

    async with SessionLocal() as session:
        yield session, True


async def _load_topics(db: AsyncSession, chat_id: int) -> dict[str, int]:
    global _cache_chat_id, _cache_topics
    if _cache_chat_id == int(chat_id):
        return dict(_cache_topics)
    row = await db.scalar(select(EconomySetting).where(EconomySetting.key == STORE_KEY))
    topics = _parse_store(row.value_json if row is not None else None, chat_id)
    _cache_chat_id = int(chat_id)
    _cache_topics = dict(topics)
    return topics


async def _write_topics(db: AsyncSession, chat_id: int, topics: dict[str, int], *, commit: bool) -> None:
    global _cache_chat_id, _cache_topics
    payload = json.dumps({"chat_id": int(chat_id), "topics": topics}, ensure_ascii=False)
    row = await db.scalar(select(EconomySetting).where(EconomySetting.key == STORE_KEY))
    if row is None:
        db.add(
            EconomySetting(
                key=STORE_KEY,
                value_json=payload,
                description="Служебные id тем закрытого чата поддержки",
            )
        )
    else:
        row.value_json = payload
    await db.flush()
    if commit:
        await db.commit()
    _cache_chat_id = int(chat_id)
    _cache_topics = dict(topics)


async def _save_topic(
    db: AsyncSession | None,
    chat_id: int,
    section: str,
    thread_id: int | None,
) -> None:
    try:
        async with _session(db) as (session, own):
            topics = await _load_topics(session, chat_id)
            if thread_id is None:
                topics.pop(section, None)
            else:
                topics[section] = int(thread_id)
            await _write_topics(session, chat_id, topics, commit=own)
    except Exception:
        log.warning("[support-topics] failed to persist topic id for %s", section, exc_info=True)
        global _cache_chat_id, _cache_topics
        if thread_id is None:
            if _cache_chat_id == int(chat_id):
                _cache_topics.pop(section, None)
        else:
            _cache_chat_id = int(chat_id)
            _cache_topics[section] = int(thread_id)


async def _cached_or_stored(db: AsyncSession | None, chat_id: int, section: str) -> int | None:
    try:
        async with _session(db) as (session, _own):
            topics = await _load_topics(session, chat_id)
            return topics.get(section)
    except Exception:
        log.warning("[support-topics] failed to read stored topics", exc_info=True)
        if _cache_chat_id == int(chat_id):
            return _cache_topics.get(section)
        return None


async def resolve_topic_id(
    section: str,
    *,
    db: AsyncSession | None = None,
    recreate: bool = False,
) -> tuple[int | None, bool]:
    """Вернуть (message_thread_id или None для General, ручной ли id из .env)."""
    if section not in SECTIONS:
        raise KeyError(section)
    chat_id = settings.support_chat_id
    if not chat_id:
        return None, False
    manual = manual_topic_id(section)
    if manual is not None:
        return manual, True

    if not recreate:
        stored = await _cached_or_stored(db, int(chat_id), section)
        if stored:
            return stored, False

    async with _lock_for(section):
        stored = await _cached_or_stored(db, int(chat_id), section)
        if stored:
            return stored, False
        created = await tg_notify.create_forum_topic(int(chat_id), topic_name(section))
        if created is None:
            log.info("[support-topics] createForumTopic failed for %s; fallback to General", section)
            return None, False
        await _save_topic(db, int(chat_id), section, created)
        return created, False


async def _send_with_topic(
    section: str,
    sender: SendFn,
    *,
    db: AsyncSession | None = None,
) -> int | None:
    thread_id, manual = await resolve_topic_id(section, db=db)
    mid = await sender(thread_id)
    if mid is not None:
        tg_notify.consume_thread_missing()
        return mid
    missing = tg_notify.consume_thread_missing()
    if not missing or not thread_id:
        return None
    if manual:
        log.info("[support-topics] manual topic %s is missing; fallback to General", section)
        return await sender(None)

    chat_id = settings.support_chat_id
    if chat_id:
        await _save_topic(db, int(chat_id), section, None)
    new_id, _manual = await resolve_topic_id(section, db=db, recreate=True)
    if new_id:
        mid = await sender(new_id)
        if mid is not None:
            tg_notify.consume_thread_missing()
            return mid
        tg_notify.consume_thread_missing()
    log.info("[support-topics] retry for %s failed; fallback to General", section)
    return await sender(None)


async def send_support_message(
    section: str,
    text: str,
    *,
    reply_markup: dict | None = None,
    db: AsyncSession | None = None,
) -> int | None:
    chat_id = settings.support_chat_id
    if not chat_id:
        return None

    async def _send(thread_id: int | None) -> int | None:
        return await tg_notify.send_chat_message(
            int(chat_id),
            text,
            reply_markup=reply_markup,
            message_thread_id=thread_id,
        )

    return await _send_with_topic(section, _send, db=db)


async def send_support_photo(
    section: str,
    photo: bytes,
    *,
    filename: str,
    mime: str,
    caption: str | None = None,
    reply_markup: dict | None = None,
    db: AsyncSession | None = None,
) -> int | None:
    chat_id = settings.support_chat_id
    if not chat_id:
        return None

    async def _send(thread_id: int | None) -> int | None:
        return await tg_notify.send_photo(
            int(chat_id),
            photo,
            filename=filename,
            mime=mime,
            caption=caption,
            reply_markup=reply_markup,
            message_thread_id=thread_id,
        )

    return await _send_with_topic(section, _send, db=db)
