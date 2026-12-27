"""Пауза города: хранение в economy_settings.city_pause без новой миграции.

По умолчанию город открыт. Переключают только владелец и деплоер.
При паузе игровые и рабочие API отвечают 503 всем, кроме владельца и деплоера.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.economy import EconomySetting
from app.models.user import User
from app.services.roles import can_deploy, is_platform_owner

logger = logging.getLogger(__name__)

KEY = "city_pause"
REASON_MAX = 180
CACHE_TTL_S = 2.0

DEFAULT: dict[str, Any] = {
    "paused": False,
    "reason": "",
    "updated_at": None,
    "updated_by": None,
}

OPEN_EXACT = frozenset({
    "/health",
    "/",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/health",
    "/api/v1/city-pause",
    "/api/v1/client-errors",
})
OPEN_PREFIXES = (
    "/api/v1/me",
    "/api/v1/support/internal",
    "/docs/",
    "/redoc/",
)

_cache: tuple[float, dict[str, Any]] | None = None


class CityPauseError(ValueError):
    """Неверные значения паузы города."""


def defaults() -> dict[str, Any]:
    return dict(DEFAULT)


def can_bypass(user: User) -> bool:
    """Владелец и деплоер работают при паузе; админ и амбассадор — нет."""
    return is_platform_owner(user) or can_deploy(user)


def can_toggle(user: User) -> bool:
    return can_bypass(user)


def _clip_reason(raw: Any) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise CityPauseError("Причина должна быть текстом")
    text = raw.strip()
    if len(text) > REASON_MAX:
        raise CityPauseError(f"Причина не длиннее {REASON_MAX} символов")
    return text


def normalize(raw: Any, *, strict: bool = False) -> dict[str, Any]:
    """Прочитать сохранённое значение. Битая запись = город открыт, если не strict."""
    out = defaults()
    if not isinstance(raw, dict):
        if strict:
            raise CityPauseError("Пауза города должна быть объектом")
        return out
    paused = raw.get("paused", False)
    if strict:
        if not isinstance(paused, bool):
            raise CityPauseError("Пауза: нужно да/нет")
        out["paused"] = paused
        out["reason"] = _clip_reason(raw.get("reason", ""))
    else:
        out["paused"] = paused is True
        reason = raw.get("reason", "")
        out["reason"] = reason.strip()[:REASON_MAX] if isinstance(reason, str) else ""
    updated_at = raw.get("updated_at")
    out["updated_at"] = updated_at if isinstance(updated_at, str) and updated_at else None
    updated_by = raw.get("updated_by")
    out["updated_by"] = updated_by if isinstance(updated_by, int) and not isinstance(updated_by, bool) else None
    return out


def public_view(state: dict[str, Any]) -> dict[str, Any]:
    reason = state.get("reason") or ""
    body: dict[str, Any] = {"paused": bool(state.get("paused"))}
    if reason:
        body["reason"] = reason
    return body


def invalidate_cache() -> None:
    global _cache
    _cache = None


def reset_state() -> None:
    invalidate_cache()


async def load(session: AsyncSession) -> dict[str, Any]:
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == KEY))
    if row is None:
        return defaults()
    try:
        raw = json.loads(row.value_json)
    except (TypeError, ValueError):
        return defaults()
    return normalize(raw)


async def load_cached(session: AsyncSession) -> dict[str, Any]:
    global _cache
    now = time.monotonic()
    if _cache is not None and (now - _cache[0]) < CACHE_TTL_S:
        return _cache[1]
    state = await load(session)
    _cache = (now, state)
    return state


async def save(
    session: AsyncSession,
    *,
    paused: bool,
    reason: str,
    user_id: int,
) -> dict[str, Any]:
    state = {
        "paused": bool(paused),
        "reason": _clip_reason(reason),
        "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "updated_by": int(user_id),
    }
    payload = json.dumps(state, ensure_ascii=False)
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == KEY))
    if row is None:
        session.add(
            EconomySetting(
                key=KEY,
                value_json=payload,
                description="Пауза города: закрыть игру для всех, кроме владельца и деплоера",
            )
        )
    else:
        row.value_json = payload
    await session.flush()
    invalidate_cache()
    return state


def path_is_open(method: str, path: str) -> bool:
    """Эндпоинты входа, /me, статуса паузы и служебные проверки бота остаются открыты."""
    if method.upper() == "OPTIONS":
        return True
    norm = path.rstrip("/") or "/"
    if norm in OPEN_EXACT or path in OPEN_EXACT:
        return True
    return any(norm == p or norm.startswith(p + "/") or path.startswith(p + "/") for p in OPEN_PREFIXES)


def paused_payload(state: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {"detail": "city_paused"}
    reason = state.get("reason") or ""
    if reason:
        body["reason"] = reason
    return body
