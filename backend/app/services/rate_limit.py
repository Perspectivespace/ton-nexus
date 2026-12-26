"""Общий rate limit на мутирующие запросы API (/api/v1).

Хранение счётчиков — в памяти процесса (скользящее окно). Рассчитано на 1 воркер uvicorn;
при запуске нескольких воркеров лимит будет применяться независимо в каждом процессе.
"""

from __future__ import annotations

import logging
import math
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Any, Callable

from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.core.telegram_auth import TelegramAuthError, validate_init_data
from app.services.roles import env_owner_ids
from app.db.session import SessionLocal, get_db
from app.models.user import User

logger = logging.getLogger(__name__)

KEY = "write_rate_limits"

MIN_WINDOW_SECONDS = 10
MAX_WINDOW_SECONDS = 3600
MAX_PER_WINDOW = 10000

CONFIG_TTL_SECONDS = 30.0
STAFF_TTL_SECONDS = 30.0
PRUNE_EVERY = 256
PRUNE_MAX_KEYS = 2000

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

EXCLUDED_PREFIXES = (
    "/api/v1/support/internal/",
    "/api/v1/admin/deploy/",
)
EXCLUDED_EXACT = frozenset({
    "/api/v1/support/internal",
    "/api/v1/admin/deploy",
})

CLIENT_ERRORS_PATH = "/api/v1/client-errors"

SENSITIVE_POST_EXACT = frozenset({
    "/api/v1/withdraw",
    "/api/v1/deposits/check",
    "/api/v1/wallet/link",
    "/api/v1/wallet/unlink",
    "/api/v1/wallet/proof-payload",
    "/api/v1/tasks",
    "/api/v1/tasks/quote",
    "/api/v1/city-ads",
    "/api/v1/city-ads/quote",
    "/api/v1/city-ads/images",
    "/api/v1/promo/create",
    "/api/v1/support/tickets",
})

SENSITIVE_POST_RE = re.compile(r"^/api/v1/tasks/\d+/(buy|submit|proof-upload|reports)$")

DEFAULT: dict[str, Any] = {
    "enabled": True,
    "exempt_staff": True,
    "window_seconds": 60,
    "general_per_window": 60,
    "sensitive_per_window": 10,
    "client_errors_per_window": 20,
}


class RateLimitError(ValueError):
    """Неверные значения настройки write_rate_limits при сохранении владельцем."""


def defaults() -> dict[str, Any]:
    return dict(DEFAULT)


def merged(raw: Any) -> dict[str, Any]:
    out = dict(DEFAULT)
    if isinstance(raw, dict):
        for k in DEFAULT:
            if k in raw:
                out[k] = raw[k]
    return out


def _parse_bool(raw: Any, label: str) -> bool:
    if not isinstance(raw, bool):
        raise RateLimitError(f"{label}: нужно да/нет")
    return raw


def _parse_int(raw: Any, label: str, *, lo: int, hi: int) -> int:
    if isinstance(raw, bool) or raw is None or raw == "":
        raise RateLimitError(f"{label}: нужно целое число от {lo} до {hi}")
    if isinstance(raw, float):
        if not math.isfinite(raw) or raw != int(raw):
            raise RateLimitError(f"{label}: нужно целое число от {lo} до {hi}")
        n = int(raw)
    elif isinstance(raw, int):
        n = raw
    elif isinstance(raw, str):
        s = raw.strip()
        if not re.fullmatch(r"-?\d+", s):
            raise RateLimitError(f"{label}: нужно целое число от {lo} до {hi}")
        n = int(s)
    else:
        raise RateLimitError(f"{label}: нужно целое число от {lo} до {hi}")
    if n < lo or n > hi:
        raise RateLimitError(f"{label}: от {lo} до {hi}")
    return n


def normalize(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RateLimitError("Настройки ограничения частоты должны быть объектом")
    cur = merged(raw)
    return {
        "enabled": _parse_bool(cur["enabled"], "Включено"),
        "exempt_staff": _parse_bool(cur["exempt_staff"], "Освободить владельца и админов"),
        "window_seconds": _parse_int(
            cur["window_seconds"], "Окно (сек)", lo=MIN_WINDOW_SECONDS, hi=MAX_WINDOW_SECONDS
        ),
        "general_per_window": _parse_int(
            cur["general_per_window"], "Общая запись", lo=0, hi=MAX_PER_WINDOW
        ),
        "sensitive_per_window": _parse_int(
            cur["sensitive_per_window"], "Чувствительные запросы", lo=0, hi=MAX_PER_WINDOW
        ),
        "client_errors_per_window": _parse_int(
            cur["client_errors_per_window"], "Отчёты об ошибках (IP)", lo=0, hi=MAX_PER_WINDOW
        ),
    }


def classify_route(method: str, path: str) -> str | None:
    """Определить группу лимита для запроса: 'general', 'sensitive', 'client_errors' или None (пропустить)."""
    m = method.upper()
    if m not in MUTATING_METHODS:
        return None
    if not (path == "/api/v1" or path.startswith("/api/v1/")):
        return None
    norm = path.rstrip("/") or "/"
    if norm in EXCLUDED_EXACT or any(path.startswith(p) for p in EXCLUDED_PREFIXES):
        return None
    if m == "POST" and norm == CLIENT_ERRORS_PATH:
        return "client_errors"
    if m == "POST" and (norm in SENSITIVE_POST_EXACT or SENSITIVE_POST_RE.match(norm)):
        return "sensitive"
    return "general"


def extract_client_ip(headers: dict[bytes, bytes], client: tuple[str, int] | None) -> str:
    xff = headers.get(b"x-forwarded-for", b"").decode("latin-1", errors="ignore").strip()
    if xff:
        first = xff.split(",", 1)[0].strip()
        if first:
            return first
    if client and client[0]:
        return str(client[0])
    return "unknown"


def verify_telegram_id(headers: dict[bytes, bytes]) -> int | None:
    """Проверить X-Telegram-Init-Data криптографически; при ошибке вернуть None (fallback на IP)."""
    raw = headers.get(b"x-telegram-init-data", b"").decode("utf-8", errors="ignore").strip()
    if not raw:
        return None
    if settings.debug and raw.startswith("dev:"):
        try:
            return int(raw.split(":", 1)[1].strip())
        except ValueError:
            return None
    try:
        data = validate_init_data(raw)
    except TelegramAuthError:
        return None
    user = data.get("user")
    if not isinstance(user, dict) or "id" not in user:
        return None
    try:
        return int(user["id"])
    except (TypeError, ValueError):
        return None


class SlidingWindowLimiter:
    """Потокобезопасный (в рамках asyncio event loop) лимитер со скользящим окном в памяти."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._buckets: dict[tuple[str, str], deque[float]] = {}
        self._ops = 0

    def check(self, bucket: str, key: str, limit: int, window_seconds: int) -> int | None:
        """Вернуть None, если запрос разрешён, или retry_after (секунд >= 1), если превышен лимит."""
        if limit <= 0:
            return None
        now = self._clock()
        cutoff = now - window_seconds
        bk = (bucket, key)
        dq = self._buckets.get(bk)
        if dq is None:
            dq = deque()
            self._buckets[bk] = dq
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            retry_after = max(1, math.ceil(dq[0] + window_seconds - now))
            return retry_after
        dq.append(now)
        self._ops += 1
        if self._ops >= PRUNE_EVERY or len(self._buckets) > PRUNE_MAX_KEYS:
            self._ops = 0
            self.prune(now, max_age=max(window_seconds, MAX_WINDOW_SECONDS))
        return None

    def prune(self, now: float | None = None, *, max_age: float = MAX_WINDOW_SECONDS) -> int:
        ts = self._clock() if now is None else now
        cutoff = ts - max_age
        removed = 0
        stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
        for k in stale:
            del self._buckets[k]
            removed += 1
        return removed

    def reset(self) -> None:
        self._buckets.clear()
        self._ops = 0


limiter = SlidingWindowLimiter()

_config_cache: tuple[float, dict[str, Any]] | None = None
_staff_cache: dict[int, tuple[float, bool]] = {}


def invalidate_config_cache() -> None:
    global _config_cache
    _config_cache = None


def invalidate_staff_cache(telegram_id: int | None = None) -> None:
    if telegram_id is None:
        _staff_cache.clear()
    else:
        _staff_cache.pop(telegram_id, None)


def reset_state() -> None:
    """Сбросить все счётчики и кэши (для тестов)."""
    limiter.reset()
    invalidate_config_cache()
    invalidate_staff_cache()


@asynccontextmanager
async def _open_session(app: Any):
    override = None
    overrides = getattr(app, "dependency_overrides", None)
    if isinstance(overrides, dict):
        override = overrides.get(get_db)
    if override is not None:
        gen = override()
        session = await gen.__anext__()
        try:
            yield session
        finally:
            try:
                await gen.aclose()
            except Exception:
                pass
        return
    async with SessionLocal() as session:
        yield session


async def _load_config(app: Any) -> dict[str, Any]:
    global _config_cache
    now = time.monotonic()
    if _config_cache is not None and (now - _config_cache[0]) < CONFIG_TTL_SECONDS:
        return _config_cache[1]
    cfg = defaults()
    try:
        from app.services.economy import get_setting

        async with _open_session(app) as session:
            raw = await get_setting(session, KEY)
            if raw is not None:
                cfg = merged(raw)
    except Exception:
        logger.debug("[rate-limit] config load failed, using defaults", exc_info=True)
    _config_cache = (now, cfg)
    return cfg


async def _is_staff(app: Any, telegram_id: int) -> bool:
    if telegram_id in env_owner_ids():
        return True
    now = time.monotonic()
    cached = _staff_cache.get(telegram_id)
    if cached is not None and (now - cached[0]) < STAFF_TTL_SECONDS:
        return cached[1]
    staff = False
    try:
        async with _open_session(app) as session:
            row = (
                await session.execute(
                    select(User.is_owner, User.is_admin).where(User.telegram_id == telegram_id)
                )
            ).first()
            if row is not None:
                staff = bool(row[0] or row[1])
    except Exception:
        logger.debug("[rate-limit] staff lookup failed for %s", telegram_id, exc_info=True)
    if len(_staff_cache) > PRUNE_MAX_KEYS:
        _staff_cache.clear()
    _staff_cache[telegram_id] = (now, staff)
    return staff


class WriteRateLimitMiddleware:
    """ASGI middleware: общий rate limit на мутирующие запросы под /api/v1."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "")
        bucket = classify_route(method, path)
        if bucket is None:
            await self.app(scope, receive, send)
            return

        fastapi_app = scope.get("app")
        cfg = await _load_config(fastapi_app)
        if not cfg.get("enabled", True):
            await self.app(scope, receive, send)
            return

        raw_headers = {k.lower(): v for k, v in scope.get("headers") or ()}
        client_ip = extract_client_ip(raw_headers, scope.get("client"))

        if bucket == "client_errors":
            key = f"ip:{client_ip}"
            limit = int(cfg.get("client_errors_per_window", 20))
        else:
            tg_id = verify_telegram_id(raw_headers)
            if tg_id is not None:
                if cfg.get("exempt_staff", True) and await _is_staff(fastapi_app, tg_id):
                    await self.app(scope, receive, send)
                    return
                key = f"tg:{tg_id}"
            else:
                key = f"ip:{client_ip}"
            limit = int(
                cfg.get("sensitive_per_window", 10)
                if bucket == "sensitive"
                else cfg.get("general_per_window", 60)
            )

        window_seconds = int(cfg.get("window_seconds", 60))
        retry_after = limiter.check(bucket, key, limit, window_seconds)
        if retry_after is not None:
            resp = JSONResponse(
                status_code=429,
                content={"detail": "rate_limited", "retry_after": retry_after},
                headers={"Retry-After": str(retry_after)},
            )
            await resp(scope, receive, send)
            return

        await self.app(scope, receive, send)
