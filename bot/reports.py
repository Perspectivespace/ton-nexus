"""Обработчики жалоб на задания в закрытом чате.

Кнопки «Принято» / «Отклонить» на карточке «Жалоба #N». Префикс callback —
report:, не ticket:. Игроку итог не отправляется: бот только вызывает
внутренний API и подтверждает разбор в закрытом чате.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx
from aiogram import Dispatcher, F
from aiogram.types import CallbackQuery

from support import (
    ERR_UNAVAILABLE,
    SupportConfig,
    TicketApiError,
    _chat_id,
    _user_id,
)

log = logging.getLogger("ton-nexus-bot")

CALLBACK_RE = re.compile(r"^report:(accept|reject):(\d+)$")
HTTP_TIMEOUT = 10.0

DECISION = {"accept": "accepted", "reject": "rejected"}

ACCEPTED_CALLBACK = "Жалоба #{id} принята"
REJECTED_CALLBACK = "Жалоба #{id} отклонена"
ACCEPTED_CHAT = "Жалоба #{id} принята"
REJECTED_CHAT = "Жалоба #{id} отклонена"
ERR_RESOLVE = "Не удалось разобрать жалобу #{id}: {reason}"
ERR_NOT_FOUND = "Жалоба #{id} не найдена."
NOT_CONFIGURED = "Жалобы не настроены (нет SUPPORT_CHAT_ID или API_BASE_URL)."
FORBIDDEN = "Разбирать жалобы могут только владелец и админы."


class ReportApi:
    """Клиент внутреннего эндпоинта /api/v1/support/internal/reports/*."""

    def __init__(self, config: SupportConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {"X-Bot-Token": self.config.bot_token, "Accept": "application/json"}

    def _url(self, path: str) -> str:
        return f"{self.config.api_base}{path}"

    def _ensure_ready(self) -> None:
        if not self.config.api_base or not self.config.bot_token:
            raise TicketApiError(NOT_CONFIGURED, unavailable=True)

    def _parse_error(self, resp: httpx.Response) -> TicketApiError:
        code = None
        message = f"HTTP {resp.status_code}"
        try:
            data = resp.json()
            detail = data.get("detail", data) if isinstance(data, dict) else data
            if isinstance(detail, dict):
                code = detail.get("code")
                message = str(detail.get("message") or detail.get("code") or message)
            elif isinstance(detail, str) and detail.strip():
                message = detail.strip()
        except Exception:
            pass
        unavailable = resp.status_code >= 500
        return TicketApiError(message, status=resp.status_code, code=code, unavailable=unavailable)

    async def resolve(
        self,
        report_id: int,
        decision: str,
        resolved_by_tg_id: int | None,
        note: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_ready()
        url = self._url(f"/api/v1/support/internal/reports/{int(report_id)}/resolve")
        payload: dict[str, Any] = {"decision": decision, "resolved_by_tg_id": resolved_by_tg_id}
        if note:
            payload["note"] = note
        try:
            resp = await self.client.post(url, headers=self._headers(), json=payload)
        except httpx.HTTPError as e:
            raise TicketApiError(ERR_UNAVAILABLE, unavailable=True) from e
        if resp.status_code >= 400:
            raise self._parse_error(resp)
        return resp.json()


def parse_callback(data: str | None) -> tuple[str, int] | None:
    m = CALLBACK_RE.match(data or "")
    if not m:
        return None
    return m.group(1), int(m.group(2))


class ReportHandlers:
    def __init__(self, config: SupportConfig, api: ReportApi):
        self.config = config
        self.api = api

    def is_support_chat(self, chat_id: int | None) -> bool:
        return self.config.chat_id is not None and chat_id == self.config.chat_id

    async def handle_callback(self, query: Any) -> list:
        from support import BotAction

        parsed = parse_callback(getattr(query, "data", None))
        if parsed is None:
            return []
        action, report_id = parsed
        message = getattr(query, "message", None)
        chat_id = _chat_id(message) if message is not None else None
        if not self.is_support_chat(chat_id):
            return [BotAction(kind="answer_callback")]
        if not self.config.enabled:
            return [BotAction(kind="answer_callback", text=NOT_CONFIGURED, show_alert=True)]
        return await self._resolve(query, message, action, report_id)

    async def _resolve(self, query: Any, message: Any, action: str, report_id: int) -> list:
        from support import BotAction

        mid = getattr(message, "message_id", None) if message is not None else None
        decision = DECISION[action]
        try:
            await self.api.resolve(report_id, decision, _user_id(query))
        except TicketApiError as e:
            log.warning("[reports] resolve report #%s failed: %s", report_id, e)
            if e.status == 404:
                reason = ERR_NOT_FOUND.format(id=report_id)
            elif e.status == 403:
                reason = FORBIDDEN
            else:
                reason = ERR_RESOLVE.format(id=report_id, reason=e.reason)
            return [
                BotAction(
                    kind="answer_callback",
                    text=reason[:200],
                    show_alert=True,
                )
            ]
        callback_text = ACCEPTED_CALLBACK if decision == "accepted" else REJECTED_CALLBACK
        chat_text = ACCEPTED_CHAT if decision == "accepted" else REJECTED_CHAT
        return [
            BotAction(kind="answer_callback", text=callback_text.format(id=report_id)),
            BotAction(kind="edit_markup", reply_markup=None, reply_to_message_id=mid),
            BotAction(
                kind="send",
                text=chat_text.format(id=report_id),
                reply_to_message_id=int(mid) if mid is not None else None,
            ),
        ]

    async def on_callback(self, query: CallbackQuery) -> None:
        actions = await self.handle_callback(query)
        await self._execute(query, getattr(query, "message", None), actions)

    async def _execute(self, query: CallbackQuery | None, message: Any, actions: list) -> None:
        for action in actions:
            try:
                if action.kind == "answer_callback":
                    if query is not None:
                        await query.answer(action.text or "", show_alert=action.show_alert)
                elif action.kind == "edit_markup":
                    if message is not None:
                        await message.edit_reply_markup(reply_markup=action.reply_markup)
                elif action.kind == "send":
                    if message is None:
                        continue
                    await message.reply(action.text or "")
            except Exception:
                log.exception("[reports] failed to apply action %s", action.kind)

    def register(self, dp: Dispatcher) -> None:
        dp.callback_query.register(self.on_callback, F.data.startswith("report:"))
