""" /start с реферальным кодом пробрасывает ref в кнопку Mini App. """

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock
from unittest.mock import AsyncMock

import main as bot_main


def _msg(text: str, lang: str = "ru"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(language_code=lang, id=1001),
        answer=AsyncMock(),
    )


class StartReferralTest(unittest.IsolatedAsyncioTestCase):
    def test_payload_parser(self):
        self.assertEqual(bot_main.referral_payload_from_start("/start ref_123"), "ref_123")
        self.assertEqual(bot_main.referral_payload_from_start("/start@neon_bot ref_9"), "ref_9")
        self.assertIsNone(bot_main.referral_payload_from_start("/start"))
        self.assertIsNone(bot_main.referral_payload_from_start("/start hello"))
        self.assertIsNone(bot_main.referral_payload_from_start("/start ref_ab"))

    def test_url_append(self):
        self.assertEqual(
            bot_main.webapp_url_for_start("https://app.example", "ref_123"),
            "https://app.example?ref=ref_123",
        )
        self.assertEqual(
            bot_main.webapp_url_for_start("https://app.example?x=1", "ref_123"),
            "https://app.example?x=1&ref=ref_123",
        )
        self.assertEqual(bot_main.webapp_url_for_start("https://app.example", None), "https://app.example")

    async def test_start_with_ref_puts_code_on_button(self):
        message = _msg("/start ref_123")
        with mock.patch.object(bot_main, "WEBAPP_URL", "https://app.example"):
            await bot_main.cmd_start(message)
        message.answer.assert_awaited()
        kb = message.answer.await_args.kwargs.get("reply_markup") or message.answer.await_args.args[1]
        url = kb.inline_keyboard[0][0].web_app.url
        self.assertEqual(url, "https://app.example?ref=ref_123")

    async def test_plain_start_keeps_bare_url(self):
        message = _msg("/start")
        with mock.patch.object(bot_main, "WEBAPP_URL", "https://app.example"):
            await bot_main.cmd_start(message)
        kb = message.answer.await_args.kwargs.get("reply_markup") or message.answer.await_args.args[1]
        url = kb.inline_keyboard[0][0].web_app.url
        self.assertEqual(url, "https://app.example")
