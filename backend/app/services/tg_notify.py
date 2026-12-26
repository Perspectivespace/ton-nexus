"""Сообщения от имени бота (Bot API sendMessage / sendPhoto). Без токена — ничего не отправляем."""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)

_API = "https://api.telegram.org/bot{token}/{method}"
_thread_missing: ContextVar[bool] = ContextVar("tg_thread_missing", default=False)


def _async_client(**kwargs):
    return httpx.AsyncClient(**kwargs)


def _token() -> str:
    return (settings.telegram_bot_token or "").strip()


def _message_id(payload: object) -> int | None:
    if not isinstance(payload, dict):
        return None
    result = payload.get("result")
    if not isinstance(result, dict):
        return None
    mid = result.get("message_id")
    try:
        return int(mid)
    except (TypeError, ValueError):
        return None


def _thread_id(payload: object) -> int | None:
    if not isinstance(payload, dict):
        return None
    result = payload.get("result")
    if not isinstance(result, dict):
        return None
    tid = result.get("message_thread_id")
    try:
        n = int(tid)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _positive_thread(value: int | None) -> int | None:
    if value is None:
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _response_json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def is_missing_thread_error(status_code: int, payload: object) -> bool:
    """Telegram 400 про удалённую или несуществующую тему форума."""
    if int(status_code) != 400:
        return False
    desc = ""
    if isinstance(payload, dict):
        desc = str(payload.get("description") or payload.get("error") or "")
    elif isinstance(payload, str):
        desc = payload
    low = desc.lower()
    return "message thread not found" in low or "thread not found" in low


def consume_thread_missing() -> bool:
    """Снять флаг последней отправки: тема не найдена. Для маршрутизации support_topics."""
    missing = bool(_thread_missing.get())
    _thread_missing.set(False)
    return missing


def _mark_thread_missing(status_code: int, payload: object) -> None:
    _thread_missing.set(is_missing_thread_error(status_code, payload))


async def send_message(chat_id: int, text: str) -> bool:
    return await send_chat_message(chat_id, text) is not None


async def send_chat_message(
    chat_id: int,
    text: str,
    *,
    reply_markup: dict | None = None,
    message_thread_id: int | None = None,
) -> int | None:
    token = _token()
    _thread_missing.set(False)
    if not token or not chat_id:
        return None
    payload: dict = {
        "chat_id": int(chat_id),
        "text": text[:4000],
        "disable_web_page_preview": True,
    }
    thread = _positive_thread(message_thread_id)
    if thread is not None:
        payload["message_thread_id"] = thread
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        async with _async_client(timeout=10) as client:
            r = await client.post(_API.format(token=token, method="sendMessage"), json=payload)
    except httpx.HTTPError as e:
        log.warning("[tg] sendMessage failed: %s", type(e).__name__)
        return None
    body = _response_json(r)
    if r.status_code != 200:
        # 403 — игрок остановил бота; 400 — чат не найден. Повторять не нужно
        _mark_thread_missing(r.status_code, body)
        log.info("[tg] sendMessage status %s", r.status_code)
        return None
    return _message_id(body)


async def send_photo(
    chat_id: int,
    photo: bytes,
    *,
    filename: str,
    mime: str,
    caption: str | None = None,
    reply_markup: dict | None = None,
    message_thread_id: int | None = None,
) -> int | None:
    """Отправка картинки в память: файл на диск не пишется."""
    token = _token()
    _thread_missing.set(False)
    if not token or not chat_id or not photo:
        return None
    data: dict[str, str] = {"chat_id": str(int(chat_id))}
    thread = _positive_thread(message_thread_id)
    if thread is not None:
        data["message_thread_id"] = str(thread)
    if caption:
        data["caption"] = caption[:1024]
    if reply_markup is not None:
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
    name = filename or "photo.jpg"
    try:
        async with _async_client(timeout=30) as client:
            r = await client.post(
                _API.format(token=token, method="sendPhoto"),
                data=data,
                files={"photo": (name, photo, mime)},
            )
    except httpx.HTTPError as e:
        log.warning("[tg] sendPhoto failed: %s", type(e).__name__)
        return None
    body = _response_json(r)
    if r.status_code != 200:
        _mark_thread_missing(r.status_code, body)
        log.info("[tg] sendPhoto status %s", r.status_code)
        return None
    return _message_id(body)


async def create_forum_topic(chat_id: int, name: str) -> int | None:
    """Создать тему форума. Без права «Управление темами» или если чат не форум — None."""
    token = _token()
    title = (name or "").strip()
    if not token or not chat_id or not title:
        return None
    payload = {"chat_id": int(chat_id), "name": title[:128]}
    try:
        async with _async_client(timeout=10) as client:
            r = await client.post(_API.format(token=token, method="createForumTopic"), json=payload)
    except httpx.HTTPError as e:
        log.warning("[tg] createForumTopic failed: %s", type(e).__name__)
        return None
    body = _response_json(r)
    if r.status_code != 200:
        log.info("[tg] createForumTopic status %s", r.status_code)
        return None
    tid = _thread_id(body)
    if tid is None:
        log.info("[tg] createForumTopic returned no message_thread_id")
    return tid


async def _bot_call(method: str, payload: dict) -> bool:
    token = _token()
    if not token:
        return False
    try:
        async with _async_client(timeout=10) as client:
            r = await client.post(_API.format(token=token, method=method), json=payload)
    except httpx.HTTPError as e:
        log.warning("[tg] %s failed: %s", method, type(e).__name__)
        return False
    if r.status_code != 200:
        log.info("[tg] %s status %s", method, r.status_code)
        return False
    try:
        data = r.json()
    except ValueError:
        return False
    return bool(isinstance(data, dict) and data.get("ok"))


async def edit_message_text(
    chat_id: int,
    message_id: int,
    text: str,
    *,
    reply_markup: dict | None = None,
) -> bool:
    if not chat_id or not message_id:
        return False
    payload: dict = {
        "chat_id": int(chat_id),
        "message_id": int(message_id),
        "text": text[:4000],
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return await _bot_call("editMessageText", payload)


async def edit_reply_markup(
    chat_id: int,
    message_id: int,
    *,
    reply_markup: dict | None = None,
) -> bool:
    if not chat_id or not message_id:
        return False
    payload: dict = {
        "chat_id": int(chat_id),
        "message_id": int(message_id),
        "reply_markup": reply_markup if reply_markup is not None else {"inline_keyboard": []},
    }
    return await _bot_call("editMessageReplyMarkup", payload)

