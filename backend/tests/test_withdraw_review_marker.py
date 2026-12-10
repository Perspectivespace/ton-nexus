"""Метка ручной проверки в Кассе (настройка `withdraw_limits.review_threshold_ton`, по умолчанию 10 TON, 0 — выключено).

Метка считается при показе очереди Кассы (`GET /withdraw/pending`) по текущему порогу: заявка от порога
включительно. Игроку (`/withdraw/mine`, ответ на создание) метка и сведения для проверки не отдаются.
Адреса в тестах — заведомо ненастоящие: сырой вид из повторяющегося байта.

Запуск из папки backend: python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import withdraw as api
from app.db.base import Base
from app.models import User, WithdrawRequest
from app.models.economy import EconomySetting
from app.models.wallet import UserWallet
from app.services import withdraw as w
from app.services import withdraw_limits as wl
from app.services.ton_wallet import normalize_address

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
UTC = timezone.utc
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
RAW_A = "0:" + "11" * 32
RAW_B = "0:" + "22" * 32
UQ_A = normalize_address(RAW_A)[1]
UQ_B = normalize_address(RAW_B)[1]
FREE = {"max_per_request_ton": "0", "daily_per_user_ton": "0", "cooldown_hours": 0, "linked_wallet_only": False}


class Threshold(unittest.TestCase):
    def test_default_is_10(self):
        self.assertEqual(wl.review_threshold(None), D("10"))
        self.assertEqual(wl.review_threshold({}), D("10"))

    def test_owner_value(self):
        self.assertEqual(wl.review_threshold({"review_threshold_ton": "25.5"}), D("25.5"))
        self.assertEqual(wl.review_threshold({"review_threshold_ton": 0}), D("0"))

    def test_unreadable_falls_back_to_default(self):
        for bad in ("abc", "-1", None, True, ""):
            self.assertEqual(wl.review_threshold({"review_threshold_ton": bad}), D("10"), bad)

    def test_needs_review_inclusive_and_zero_off(self):
        self.assertTrue(wl.needs_review(D("10"), D("10")))
        self.assertTrue(wl.needs_review(D("10.000000001"), D("10")))
        self.assertFalse(wl.needs_review(D("9.999999999"), D("10")))
        self.assertFalse(wl.needs_review(D("1000"), D("0")))


class Queue(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.S() as s:
            s.add_all([
                User(telegram_id=7, balance=D("1000"), username="vasya"),
                User(telegram_id=8, balance=D("1000")),
                User(telegram_id=9, balance=D("0"), is_owner=True),
            ])
            await s.commit()

    async def limits(self, **patch):
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == wl.KEY))
            val = json.dumps({**wl.DEFAULT, **FREE, **patch})
            if row:
                row.value_json = val
            else:
                s.add(EconomySetting(key=wl.KEY, value_json=val))
            await s.commit()

    async def user(self, s, tg):
        return await s.scalar(select(User).where(User.telegram_id == tg))

    async def link(self, raw=RAW_A, tg=7, linked_at=NOW - timedelta(days=3)):
        async with self.S() as s:
            u = await self.user(s, tg)
            s.add(UserWallet(user_id=u.id, address_raw=raw, address=normalize_address(raw)[1], network="mainnet", linked_at=linked_at))
            await s.commit()

    async def ask(self, amount, addr=UQ_A, tg=7):
        async with self.S() as s:
            u = await self.user(s, tg)
            v = await w.create_request(s, user=u, amount=D(amount), wallet_address=addr)
            await s.commit()
            return v

    async def close(self, rid, status):
        async with self.S() as s:
            r = await s.get(WithdrawRequest, rid)
            r.status = status
            await s.commit()

    async def queue(self, tg=9):
        async with self.S() as s:
            actor = await self.user(s, tg)
            return await api.pending_withdrawals(user=actor, db=s)

    async def test_default_threshold_marks_from_10(self):
        await self.limits()
        await self.ask("9.9")
        await self.ask("10", tg=8)
        rows = {r.user_telegram_id: r for r in await self.queue()}
        self.assertFalse(rows[7].needs_review)
        self.assertTrue(rows[8].needs_review)
        self.assertEqual(rows[8].review_threshold_ton, D("10"))

    async def test_owner_changes_threshold_queue_recalculates(self):
        await self.limits()
        await self.ask("12")
        self.assertTrue((await self.queue())[0].needs_review)
        await self.limits(review_threshold_ton="20")
        row = (await self.queue())[0]
        self.assertFalse(row.needs_review)
        self.assertEqual(row.review_threshold_ton, D("20"))

    async def test_zero_turns_marker_off(self):
        await self.limits(review_threshold_ton="0")
        await self.ask("500")
        row = (await self.queue())[0]
        self.assertFalse(row.needs_review)
        self.assertEqual(row.review_threshold_ton, D("0"))

    async def test_sending_request_keeps_marker(self):
        await self.limits()
        v = await self.ask("15")
        await self.close(v.id, "sending")
        row = (await self.queue())[0]
        self.assertEqual(row.status, "sending")
        self.assertTrue(row.needs_review)

    async def test_linked_wallet_matches_request(self):
        await self.limits(linked_wallet_only=True)
        await self.link(RAW_A)
        await self.ask("12", addr=UQ_A)
        row = (await self.queue())[0]
        self.assertEqual(row.linked_wallet_address, UQ_A)
        self.assertTrue(row.linked_wallet_matches)
        self.assertEqual(row.wallet_changes, 0)
        self.assertIsNotNone(row.linked_wallet_linked_at)
        self.assertIsNotNone(row.user_created_at)

    async def test_relinked_after_request_shows_other_wallet(self):
        await self.limits(linked_wallet_only=True)
        await self.link(RAW_A)
        await self.ask("12", addr=UQ_A)
        async with self.S() as s:
            u = await self.user(s, 7)
            old = await s.scalar(select(UserWallet).where(UserWallet.user_id == u.id, UserWallet.unlinked_at.is_(None)))
            old.unlinked_at = NOW
            s.add(UserWallet(user_id=u.id, address_raw=RAW_B, address=UQ_B, network="mainnet", linked_at=NOW))
            await s.commit()
        row = (await self.queue())[0]
        self.assertEqual(row.wallet_address, UQ_A)
        self.assertEqual(row.linked_wallet_address, UQ_B)
        self.assertFalse(row.linked_wallet_matches)
        self.assertEqual(row.wallet_changes, 1)

    async def test_no_linked_wallet(self):
        await self.limits()
        await self.ask("12")
        row = (await self.queue())[0]
        self.assertIsNone(row.linked_wallet_address)
        self.assertIsNone(row.linked_wallet_matches)

    async def test_recent_history_excludes_this_request_newest_first_max_5(self):
        await self.limits()
        ids = []
        for i, st in enumerate(["paid", "rejected", "paid", "paid", "rejected", "paid"]):
            v = await self.ask(str(i + 1))
            await self.close(v.id, st)
            ids.append(v.id)
        cur = await self.ask("12")
        row = (await self.queue())[0]
        got = [r.id for r in row.recent_withdrawals]
        self.assertNotIn(cur.id, got)
        self.assertEqual(got, list(reversed(ids))[:5])
        self.assertEqual(row.recent_withdrawals[0].status, "paid")

    async def test_player_endpoints_have_no_marker(self):
        await self.limits()
        async with self.S() as s:
            u = await self.user(s, 7)
            created = await api.create_withdraw(api.CreateBody(amount=D("12"), wallet_address=UQ_A), user=u, db=s)
        self.assertNotIn("needs_review", created.model_dump())
        async with self.S() as s:
            u = await self.user(s, 7)
            mine = await api.my_withdrawals(limit=50, user=u, db=s)
        self.assertEqual(len(mine), 1)
        self.assertNotIn("needs_review", mine[0].model_dump())
        self.assertNotIn("recent_withdrawals", mine[0].model_dump())

    async def test_queue_is_staff_only(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as cm:
            await self.queue(tg=7)
        self.assertEqual(cm.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
