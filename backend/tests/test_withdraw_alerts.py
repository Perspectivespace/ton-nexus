"""Оповещения владельцу о заявках на вывод в закрытый чат (issue #232).

Карточка уходит после commit создания заявки. Порог и флаг — из `withdraw_limits`.
В тексте нет адреса кошелька и Telegram ID. Пустой чат или ошибка Telegram заявку не ломают.

Запуск из папки backend: python -m pytest tests/test_withdraw_alerts.py
"""

from __future__ import annotations

import json
import unittest
import warnings
from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import withdraw as api
from app.core.config import settings
from app.db.base import Base
from app.models import User, WithdrawRequest
from app.models.economy import EconomySetting
from app.services import support_topics
from app.services import withdraw as w
from app.services import withdraw_alerts as alerts
from app.services import withdraw_limits as wl

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
WALLET = "UQ" + "A" * 46
UTC = timezone.utc
TG_ID = 90001234
BOT = "test-bot-token-withdraw-alerts"
CHAT = -1001999000222  # условный id закрытого чата, не настоящий
FREE = {
    "max_per_request_ton": "0",
    "daily_per_user_ton": "0",
    "cooldown_hours": 0,
    "linked_wallet_only": False,
}


class FakeTg:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None

    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        if str(url).endswith("/createForumTopic"):
            return FakeTg.Topic(13)
        n = sum(
            1
            for c in FakeTg.calls
            if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
        )
        return FakeTg.Resp(1000 + n)

    class Topic:
        def __init__(self, tid):
            self.status_code = 200
            self._tid = tid

        def json(self):
            return {"ok": True, "result": {"message_thread_id": self._tid}}

    class Resp:
        def __init__(self, mid):
            self.status_code = 200
            self._mid = mid

        def json(self):
            return {"ok": True, "result": {"message_id": self._mid}}


class FailTg(FakeTg):
    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        r = FakeTg.Resp(0)
        r.status_code = 403
        return r


class FormatTest(unittest.TestCase):
    def test_title_player_and_msk_without_secrets(self):
        user = User(id=17, telegram_id=TG_ID, username="vasya", first_name="Вася")
        view = w.WithdrawView(
            id=42,
            user_id=17,
            amount=D("12.5"),
            wallet_address=WALLET,
            status="pending",
            admin_note=None,
            created_at=datetime(2026, 12, 26, 11, 21, tzinfo=UTC),  # 14:21 МСК
            reviewed_at=None,
            username="vasya",
            first_name="Вася",
            user_telegram_id=TG_ID,
        )
        card = alerts.format_card(view, user, review_threshold=D("10"))
        self.assertTrue(card.startswith("Вывод #42 · 12.5 TON"))
        self.assertFalse(card.startswith("Тикет #"))
        self.assertFalse(card.startswith("Жалоба #"))
        self.assertIn("Крупная · проверь вручную", card)
        self.assertIn("@vasya", card)
        self.assertIn("26.12.2026 14:21 МСК", card)
        self.assertNotIn(WALLET, card)
        self.assertNotIn(str(TG_ID), card)
        self.assertNotIn("tg_id", card)

    def test_name_and_internal_id_without_username(self):
        user = User(id=8, telegram_id=TG_ID, username=None, first_name="Пётр", last_name="Иванов")
        view = w.WithdrawView(
            id=3,
            user_id=8,
            amount=D("1"),
            wallet_address=WALLET,
            status="pending",
            admin_note=None,
            created_at=datetime(2026, 12, 26, 21, 5, tzinfo=UTC),  # 00:05 МСК 27-го
            reviewed_at=None,
            first_name="Пётр",
            user_telegram_id=TG_ID,
        )
        card = alerts.format_card(view, user, review_threshold=D("10"))
        self.assertIn("Пётр Иванов #8", card)
        self.assertNotIn("Крупная · проверь вручную", card)
        self.assertIn("27.12.2026 00:05 МСК", card)
        self.assertNotIn(str(TG_ID), card)
        self.assertNotIn(WALLET, card)

    def test_threshold_zero_alerts_all_and_disabled_skips(self):
        self.assertTrue(alerts.should_alert(D("0.2"), enabled=True, threshold=D("0")))
        self.assertTrue(alerts.should_alert(D("10"), enabled=True, threshold=D("10")))
        self.assertFalse(alerts.should_alert(D("9.9"), enabled=True, threshold=D("10")))
        self.assertFalse(alerts.should_alert(D("50"), enabled=False, threshold=D("0")))


class ApiAlertTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        FakeTg.calls = []
        support_topics.reset()
        self.addCleanup(support_topics.reset)
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.S() as s:
            s.add(User(telegram_id=TG_ID, username="vasya", first_name="Вася", balance=D("1000")))
            await s.commit()
        self.patches = [
            mock.patch.object(settings, "telegram_bot_token", BOT),
            mock.patch.object(settings, "support_chat_id", CHAT),
            mock.patch("app.services.tg_notify._async_client", FakeTg),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    async def limits(self, **patch):
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == wl.KEY))
            val = json.dumps({**wl.DEFAULT, **FREE, **patch})
            if row:
                row.value_json = val
            else:
                s.add(EconomySetting(key=wl.KEY, value_json=val))
            await s.commit()

    async def post(self, amount):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == TG_ID))
            return await api.create_withdraw(api.CreateBody(amount=D(str(amount)), wallet_address=WALLET), user=u, db=s)

    def sent_texts(self) -> list[str]:
        return [c["json"]["text"] for c in FakeTg.calls if c.get("json") and "text" in c["json"]]

    async def test_sends_when_amount_meets_threshold(self):
        await self.limits(alerts_enabled=True, alert_threshold_ton="10", review_threshold_ton="10")
        out = await self.post("10")
        self.assertEqual(out.status, "pending")
        texts = self.sent_texts()
        self.assertEqual(len(texts), 1)
        card = texts[0]
        self.assertTrue(card.startswith(f"Вывод #{out.id} · 10 TON"))
        self.assertIn("Крупная · проверь вручную", card)
        self.assertIn("@vasya", card)
        self.assertIn("МСК", card)
        self.assertNotIn(WALLET, card)
        self.assertNotIn(str(TG_ID), card)
        send_calls = [c for c in FakeTg.calls if str(c["url"]).endswith("/sendMessage")]
        payload = send_calls[0]["json"]
        self.assertNotIn("reply_markup", payload)
        self.assertEqual(payload["chat_id"], CHAT)

    async def test_large_mark_follows_review_threshold(self):
        await self.limits(alert_threshold_ton="5", review_threshold_ton="20")
        out = await self.post("12")
        self.assertEqual(out.status, "pending")
        card = self.sent_texts()[0]
        self.assertNotIn("Крупная · проверь вручную", card)

        async with self.S() as s:
            row = await s.scalar(select(WithdrawRequest))
            row.status = "paid"
            await s.commit()
        FakeTg.calls = []
        await self.limits(alert_threshold_ton="5", review_threshold_ton="10")
        out2 = await self.post("12")
        self.assertIn("Крупная · проверь вручную", self.sent_texts()[0])
        self.assertEqual(out2.status, "pending")

    async def test_no_send_below_threshold(self):
        await self.limits(alerts_enabled=True, alert_threshold_ton="10")
        out = await self.post("9.9")
        self.assertEqual(out.status, "pending")
        self.assertEqual(FakeTg.calls, [])

    async def test_no_send_when_alerts_disabled(self):
        await self.limits(alerts_enabled=False, alert_threshold_ton="0")
        out = await self.post("15")
        self.assertEqual(out.status, "pending")
        self.assertEqual(FakeTg.calls, [])

    async def test_threshold_zero_sends_every_request(self):
        await self.limits(alerts_enabled=True, alert_threshold_ton="0", review_threshold_ton="10")
        out = await self.post("0.2")
        self.assertEqual(out.status, "pending")
        texts = self.sent_texts()
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(f"Вывод #{out.id} · 0.2 TON"))
        self.assertNotIn("Крупная · проверь вручную", texts[0])

    async def test_empty_chat_id_does_not_break_request(self):
        await self.limits(alert_threshold_ton="10")
        with mock.patch.object(settings, "support_chat_id", None):
            with self.assertLogs("app.services.withdraw_alerts", "WARNING") as cm:
                out = await self.post("12")
        self.assertEqual(out.status, "pending")
        self.assertEqual(FakeTg.calls, [])
        self.assertTrue(any("SUPPORT_CHAT_ID" in line for line in cm.output))
        async with self.S() as s:
            row = await s.scalar(select(WithdrawRequest))
            self.assertEqual(row.status, "pending")
            self.assertEqual(Decimal(row.amount), D("12"))

    async def test_telegram_error_does_not_break_request(self):
        await self.limits(alert_threshold_ton="10")
        FakeTg.calls = []
        with mock.patch("app.services.tg_notify._async_client", FailTg):
            with self.assertLogs("app.services.withdraw_alerts", "WARNING") as cm:
                out = await self.post("12")
        self.assertEqual(out.status, "pending")
        self.assertTrue(any("failed to send" in line for line in cm.output))
        async with self.S() as s:
            row = await s.scalar(select(WithdrawRequest))
            self.assertIsNotNone(row)

    async def test_notify_exception_does_not_break_request(self):
        await self.limits(alert_threshold_ton="10")

        async def boom(*_a, **_k):
            raise RuntimeError("telegram down")

        with mock.patch("app.services.tg_notify.send_chat_message", boom):
            with self.assertLogs("app.services.withdraw_alerts", "WARNING"):
                out = await self.post("12")
        self.assertEqual(out.status, "pending")

    async def test_failed_create_does_not_alert(self):
        await self.limits(alert_threshold_ton="0")
        from fastapi import HTTPException

        with self.assertRaises(HTTPException):
            await self.post("5000")
        self.assertEqual(FakeTg.calls, [])


if __name__ == "__main__":
    unittest.main()
