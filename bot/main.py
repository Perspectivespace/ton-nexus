"""
Thin Telegram bot — /start + Mini App button, plus support-ticket
handlers in the closed support chat (see support.py) and report
buttons on «Жалоба #N» cards (see reports.py).
No economy logic; that lives in FastAPI.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re

import httpx
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from dotenv import load_dotenv

from reports import ReportApi, ReportHandlers
from support import (
    HTTP_TIMEOUT,
    SupportConfig,
    SupportHandlers,
    TicketApi,
    parse_support_chat_id,
)
from texts import text

load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ton-nexus-bot")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
WEBAPP_URL = os.getenv("WEBAPP_URL", "").rstrip("/")
API_BASE_URL = (os.getenv("API_BASE_URL") or "").strip().rstrip("/")
SUPPORT_CHAT_ID = parse_support_chat_id(os.getenv("SUPPORT_CHAT_ID"))
OWNER_IDS = {
    int(x.strip())
    for x in os.getenv("TELEGRAM_OWNER_IDS", "").split(",")
    if x.strip().isdigit()
}

REF_PAYLOAD_RE = re.compile(r"^ref_[0-9]+$")


def referral_payload_from_start(text: str | None) -> str | None:
    """Достаёт ref_<digits> из `/start ref_123`. Иной аргумент — как обычный /start."""
    if not text:
        return None
    parts = text.strip().split()
    if len(parts) < 2:
        return None
    payload = parts[1]
    if REF_PAYLOAD_RE.fullmatch(payload):
        return payload
    return None


def webapp_url_for_start(base: str, payload: str | None) -> str:
    url = (base or "").rstrip("/")
    if not url or not payload:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}ref={payload}"


def webapp_keyboard(lang_code: str | None = None, ref_code: str | None = None) -> InlineKeyboardMarkup | None:
    if not WEBAPP_URL:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=text("open", lang_code),
                    web_app=WebAppInfo(url=webapp_url_for_start(WEBAPP_URL, ref_code)),
                )
            ]
        ]
    )


def _code(message: Message) -> str | None:
    return message.from_user.language_code if message.from_user else None


async def cmd_start(message: Message) -> None:
    code = _code(message)
    payload = referral_payload_from_start(getattr(message, "text", None))
    kb = webapp_keyboard(code, payload)
    body = text("welcome", code)
    if not kb:
        body += text("no_url", code)
    await message.answer(body, reply_markup=kb, parse_mode="HTML")


async def cmd_app(message: Message) -> None:
    await cmd_start(message)


async def cmd_help(message: Message) -> None:
    await message.answer(text("help", _code(message)))


async def cmd_ping(message: Message) -> None:
    if message.from_user and message.from_user.id in OWNER_IDS:
        await message.answer("pong · owner")
    else:
        await message.answer("pong")


async def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is required")

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.message.register(cmd_start, CommandStart())
    dp.message.register(cmd_app, Command("app"))
    dp.message.register(cmd_help, Command("help"))
    dp.message.register(cmd_ping, Command("ping"))

    cfg = SupportConfig(
        chat_id=SUPPORT_CHAT_ID,
        api_base=API_BASE_URL,
        bot_token=BOT_TOKEN,
    )
    if SUPPORT_CHAT_ID is not None and not API_BASE_URL:
        log.warning("[support] SUPPORT_CHAT_ID is set, but API_BASE_URL is empty; ticket buttons will not work")

    async with httpx.AsyncClient(timeout=httpx.Timeout(HTTP_TIMEOUT)) as http:
        SupportHandlers(cfg, TicketApi(cfg, http)).register(dp)
        ReportHandlers(cfg, ReportApi(cfg, http)).register(dp)
        log.info(
            "starting thin bot; webapp=%s support_chat=%s api=%s",
            WEBAPP_URL or "(not set)",
            SUPPORT_CHAT_ID if SUPPORT_CHAT_ID is not None else "(not set)",
            API_BASE_URL or "(not set)",
        )
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
