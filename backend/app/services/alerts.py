"""Алерты владельцу о 5xx сервера и всплесках ошибок клиента.

Счётчики живут в памяти процесса (один воркер uvicorn), без миграций и без cron.
Отправка в закрытый чат не блокирует ответ клиенту. Пустой SUPPORT_CHAT_ID или
отсутствие токена — тихий пропуск. Секреты, IP, адреса кошельков и Telegram ID
в текст алерта не пишем.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.services import gameday
from app.services import support_topics

log = logging.getLogger(__name__)

SERVER_5XX_COOLDOWN_S = 900.0  # 15 минут
CLIENT_ERROR_WINDOW_S = 300.0  # 5 минут
CLIENT_ERROR_THRESHOLD = 20
CLIENT_ERROR_COOLDOWN_S = 1800.0  # 30 минут
CLIENT_ERROR_MSG_LIMIT = 180
PATH_LIMIT = 200

HEALTH_PATHS = frozenset({"/health", "/api/v1/health"})

Clock = Callable[[], float]
Sender = Callable[[str], Any]

_clock: Clock = time.monotonic
_sender: Sender | None = None
_tasks: set[asyncio.Task[Any]] = set()

_server_last_alert_at: float | None = None
_server_pending = 0
_server_last_method = "GET"
_server_last_path = "/"
_server_last_status = 500

_client_events: deque[tuple[float, str, str]] = deque()
_client_last_alert_at: float | None = None


def configure(*, clock: Clock | None = None, sender: Sender | None = None) -> None:
    """Подмена часов и отправителя для тестов. None оставляет текущее значение."""
    global _clock, _sender
    if clock is not None:
        _clock = clock
    if sender is not None:
        _sender = sender


def reset() -> None:
    """Сброс счётчиков, часов и отправителя. Для тестов."""
    global _clock, _sender
    global _server_last_alert_at, _server_pending
    global _server_last_method, _server_last_path, _server_last_status
    global _client_last_alert_at
    _clock = time.monotonic
    _sender = None
    _server_last_alert_at = None
    _server_pending = 0
    _server_last_method = "GET"
    _server_last_path = "/"
    _server_last_status = 500
    _client_events.clear()
    _client_last_alert_at = None


async def flush() -> None:
    """Дождаться уже запущенных отправок. Для тестов."""
    pending = [t for t in list(_tasks) if not t.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


def format_msk(dt: datetime | None = None) -> str:
    now = dt or datetime.now(timezone.utc)
    aware = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    local = aware.astimezone(gameday.MSK)
    return local.strftime("%d.%m.%Y %H:%M") + " МСК"


def clean_path(path: str | None) -> str:
    """Путь без query-строки и фрагмента, чтобы в алерт не попали токены."""
    raw = str(path or "")
    cut = raw.split("?", 1)[0].split("#", 1)[0].strip() or "/"
    return cut[:PATH_LIMIT]


def is_health_path(path: str | None) -> bool:
    return clean_path(path) in HEALTH_PATHS


def _clip_message(message: str | None) -> str:
    text = " ".join(str(message or "").split())
    if len(text) <= CLIENT_ERROR_MSG_LIMIT:
        return text or "(без сообщения)"
    return text[: CLIENT_ERROR_MSG_LIMIT - 1].rstrip() + "…"


def format_server_alert(*, method: str, path: str, status_code: int, count: int) -> str:
    verb = (method or "GET").upper()[:16]
    lines = [
        "Алерт · сервер 5xx",
        f"{verb} {clean_path(path)} → {int(status_code)}",
        f"Сбоев: {int(count)}",
        f"Время: {format_msk()}",
    ]
    return "\n".join(lines)


def format_client_alert(*, reports: int, groups: int, top_message: str) -> str:
    lines = [
        "Алерт · всплеск ошибок клиента",
        f"Отчётов за 5 мин: {int(reports)}",
        f"Групп: {int(groups)}",
        f"Частая ошибка: {_clip_message(top_message)}",
        f"Время: {format_msk()}",
    ]
    return "\n".join(lines)


def _schedule(text: str) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        log.warning("[alerts] no running event loop; skip send")
        return
    task = loop.create_task(_send(text))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _default_sender(text: str) -> None:
    chat_id = settings.support_chat_id
    if not chat_id:
        return
    if not (settings.telegram_bot_token or "").strip():
        return
    mid = await support_topics.send_support_message("alerts", text)
    if mid is None:
        log.warning("[alerts] failed to send alert to support chat")


async def _send(text: str) -> None:
    sender = _sender if _sender is not None else _default_sender
    try:
        result = sender(text)
        if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
            await result
    except Exception:
        log.warning("[alerts] send failed", exc_info=True)


def record_server_5xx(method: str, path: str, status_code: int) -> None:
    """Учесть ответ 5xx. Первый сразу, дальше пауза 15 минут с подсчётом пропущенных."""
    try:
        if int(status_code) < 500:
            return
        cleaned = clean_path(path)
        if cleaned in HEALTH_PATHS:
            return
        now = float(_clock())
        global _server_last_alert_at, _server_pending
        global _server_last_method, _server_last_path, _server_last_status
        _server_pending += 1
        _server_last_method = method or "GET"
        _server_last_path = cleaned
        _server_last_status = int(status_code)
        if _server_last_alert_at is not None and (now - _server_last_alert_at) < SERVER_5XX_COOLDOWN_S:
            return
        count = _server_pending
        _server_pending = 0
        _server_last_alert_at = now
        _schedule(
            format_server_alert(
                method=_server_last_method,
                path=_server_last_path,
                status_code=_server_last_status,
                count=count,
            )
        )
    except Exception:
        log.warning("[alerts] record_server_5xx failed", exc_info=True)


def _prune_client_events(now: float) -> None:
    while _client_events and (now - _client_events[0][0]) > CLIENT_ERROR_WINDOW_S:
        _client_events.popleft()


def _top_client_message() -> tuple[int, int, str]:
    reports = len(_client_events)
    by_fp: Counter[str] = Counter()
    messages: dict[str, str] = {}
    for _ts, fp, msg in _client_events:
        by_fp[fp] += 1
        messages[fp] = msg
    if not by_fp:
        return 0, 0, "(без сообщения)"
    top_fp = sorted(by_fp.items(), key=lambda item: (-item[1], item[0]))[0][0]
    return reports, len(by_fp), messages.get(top_fp, "(без сообщения)")


def record_client_error(fingerprint: str, message: str, route: str | None = None) -> None:
    """Учесть принятый отчёт клиента. Алерт при >= 20 за 5 минут, затем пауза 30 минут."""
    try:
        now = float(_clock())
        fp = str(fingerprint or "")[:64] or "unknown"
        msg = _clip_message(message)
        _client_events.append((now, fp, msg))
        _prune_client_events(now)
        reports, groups, top = _top_client_message()
        if reports < CLIENT_ERROR_THRESHOLD:
            return
        global _client_last_alert_at
        if _client_last_alert_at is not None and (now - _client_last_alert_at) < CLIENT_ERROR_COOLDOWN_S:
            return
        _client_last_alert_at = now
        _schedule(format_client_alert(reports=reports, groups=groups, top_message=top))
    except Exception:
        log.warning("[alerts] record_client_error failed", exc_info=True)


class Server5xxAlertMiddleware:
    """ASGI middleware: 5xx и необработанные исключения → record_server_5xx."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET")
        path = str(scope.get("path") or "")
        recorded = False

        async def send_wrapper(message: dict) -> None:
            nonlocal recorded
            if message.get("type") == "http.response.start":
                status = int(message.get("status") or 0)
                if status >= 500 and not recorded:
                    recorded = True
                    record_server_5xx(method, path, status)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            if not recorded:
                recorded = True
                record_server_5xx(method, path, 500)
            raise
