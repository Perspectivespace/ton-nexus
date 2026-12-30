"""История журнала и список игроков для владельца.

Доступ, фильтры, пагинация, подписи источников, поиск, сортировки, сигналы,
в ответах нет telegram_id и адресов кошельков.
Запуск из backend: python -m unittest tests.test_owner_user_history_list
"""

from __future__ import annotations

import asyncio
import itertools
import json
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.models.balance import BalanceHistory
from app.models.promo import PromoCode
from app.models.referral import ReferralReward
from app.models.task import Task
from app.models.user import User
from app.models.withdraw import WithdrawRequest
from app.services import owner_user_history as hist
from app.services import owner_user_list as lst
from app.services import roles

D = Decimal
UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
_TG = itertools.count(92000)
ADDR_A = "UQ" + "C" * 46


def run(coro):
    return asyncio.run(coro)


async def _env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _user(s, **kw) -> User:
    kw.setdefault("balance", D("0"))
    kw.setdefault("created_at", NOW - timedelta(days=10))
    kw.setdefault("last_seen_at", NOW)
    u = User(telegram_id=next(_TG), **kw)
    s.add(u)
    await s.flush()
    return u


async def _hist(s, user, *, op, amount, btype, at=None, ref_type=None, ref_id=None, desc=None):
    row = BalanceHistory(
        user_id=user.id,
        operation_type=op,
        amount=D(amount),
        balance_type=btype,
        description=desc,
        reference_type=ref_type,
        reference_id=ref_id,
        balance_after=D(user.balance),
        created_at=at or NOW,
    )
    s.add(row)
    await s.flush()
    return row


class HistoryServiceTest(unittest.TestCase):
    def test_filters_pagination_and_labels(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    u = await _user(s, balance=D("1"))
                    task = Task(
                        creator_id=u.id,
                        title="Скачай приложение",
                        description="D",
                        reward=D("0.1"),
                        total_slots=1,
                        status="active",
                    )
                    s.add(task)
                    promo = PromoCode(code="NEON1", reward_ton=D("0.1"))
                    s.add(promo)
                    invitee = await _user(s, username="friend")
                    await s.flush()
                    reward = ReferralReward(
                        inviter_id=u.id,
                        invitee_id=invitee.id,
                        target_level=3,
                        amount_ton=D("0.05"),
                        awarded_at=NOW,
                    )
                    s.add(reward)
                    req = WithdrawRequest(
                        user_id=u.id, amount=D("0.20"), wallet_address=ADDR_A, status="pending"
                    )
                    s.add(req)
                    await s.flush()
                    old = await _hist(
                        s, u, op="credit", amount="0.10", btype="tasks",
                        ref_type="task_submission", ref_id=999001, at=NOW - timedelta(days=2),
                    )
                    # submission missing — still must not crash; use task ref instead for live label
                    live = await _hist(
                        s, u, op="credit", amount="0.10", btype="tasks",
                        ref_type="task", ref_id=task.id, at=NOW - timedelta(hours=3),
                    )
                    await _hist(
                        s, u, op="credit", amount="0.05", btype="referral",
                        ref_type="referral_reward", ref_id=reward.id,
                    )
                    await _hist(
                        s, u, op="credit", amount="0.10", btype="promo",
                        ref_type="promo", ref_id=promo.id,
                    )
                    await _hist(s, u, op="credit", amount="0.02", btype="prize_wheel")
                    await _hist(s, u, op="credit", amount="0.03", btype="mystery_bonus")
                    wd = await _hist(
                        s, u, op="debit", amount="0.20", btype="withdraw",
                        ref_type="withdraw", ref_id=req.id,
                    )
                    await s.commit()

                    page = await hist.list_history(s, u.id, limit=3)
                    self.assertEqual(len(page["items"]), 3)
                    self.assertIsNotNone(page["next_cursor"])
                    page2 = await hist.list_history(s, u.id, limit=3, cursor=page["next_cursor"])
                    ids = [x["id"] for x in page["items"] + page2["items"]]
                    self.assertEqual(ids, sorted(ids, reverse=True))

                    only_tasks = await hist.list_history(s, u.id, group="tasks")
                    self.assertTrue(all(x["group"] == "tasks" for x in only_tasks["items"]))
                    credits = await hist.list_history(s, u.id, direction="credit")
                    self.assertTrue(all(x["direction"] == "credit" for x in credits["items"]))
                    typed = await hist.list_history(s, u.id, balance_type="promo")
                    self.assertEqual(len(typed["items"]), 1)
                    period = await hist.list_history(s, u.id, since="2026-12-29", until="2026-12-29")
                    self.assertTrue(all(x["created_at"].startswith("2026-12-29") for x in period["items"]))

                    all_rows = await hist.list_history(s, u.id, limit=50)
                    by_id = {x["id"]: x for x in all_rows["items"]}
                    self.assertIn("Скачай приложение", by_id[live.id]["source"]["label"])
                    self.assertEqual(by_id[live.id]["source"]["path"], f"/tasks/{task.id}")
                    self.assertIn("@friend", next(x["source"]["label"] for x in all_rows["items"] if x["balance_type"] == "referral"))
                    self.assertIn("NEON1", next(x["source"]["label"] for x in all_rows["items"] if x["balance_type"] == "promo"))
                    wheel = next(x for x in all_rows["items"] if x["balance_type"] == "prize_wheel")
                    self.assertEqual(wheel["source"]["label"], "Колесо")
                    self.assertIsNone(wheel["source"]["path"])
                    other = next(x for x in all_rows["items"] if x["balance_type"] == "mystery_bonus")
                    self.assertEqual(other["group"], "other")
                    self.assertIn("удалено", by_id[old.id]["source"]["label"])
                    witem = by_id[wd.id]
                    self.assertEqual(witem["group"], "withdrawals")
                    self.assertEqual(witem["group_label"], "Вывод")
                    self.assertEqual(witem["source"]["withdraw_id"], req.id)
                    self.assertEqual(witem["source"]["withdraw_status"], "pending")
                    refund = await _hist(
                        s, u, op="credit", amount="0.20", btype="withdraw",
                        ref_type="withdraw", ref_id=req.id,
                    )
                    await s.commit()
                    refund_row = (await hist.list_history(s, u.id, limit=50))
                    refund_item = next(x for x in refund_row["items"] if x["id"] == refund.id)
                    self.assertEqual(refund_item["group"], "refunds")
                    self.assertEqual(refund_item["group_label"], "Возвраты")
                    only_refunds = await hist.list_history(s, u.id, group="refunds")
                    self.assertTrue(all(x["group"] == "refunds" for x in only_refunds["items"]))
                    self.assertFalse(any(x["id"] == wd.id for x in only_refunds["items"]))
                    dumped = json.dumps(all_rows)
                    self.assertNotIn(ADDR_A, dumped)
                    self.assertNotIn("telegram_id", dumped)
                    self.assertNotIn("wallet", dumped)
            finally:
                await engine.dispose()

        run(body())


class ListServiceTest(unittest.TestCase):
    def test_search_sort_filters_signals(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    rich = await _user(s, username="richman", first_name="Богатый", balance=D("5"))
                    poor = await _user(s, username="poorman", first_name="Бедный", balance=D("0.10"))
                    flagged = await _user(s, username="flagged", first_name="Сигнал", balance=D("0.20"), integrity=200)
                    opener = await _user(s, username="opener", balance=D("1"))
                    s.add(WithdrawRequest(user_id=opener.id, amount=D("0.20"), wallet_address=ADDR_A, status="pending"))
                    await _hist(s, rich, op="credit", amount="5", btype="tasks")
                    await _hist(s, poor, op="credit", amount="0.10", btype="daily")
                    await _hist(s, opener, op="credit", amount="1.20", btype="miner")
                    await _hist(s, opener, op="debit", amount="0.20", btype="withdraw")
                    paid = await _user(s, username="paidguy", balance=D("0"))
                    s.add(WithdrawRequest(user_id=paid.id, amount=D("0.50"), wallet_address=ADDR_A, status="paid"))
                    await s.commit()

                    found = await lst.list_users(s, q="@rich", now=NOW)
                    self.assertEqual([x["username"] for x in found["items"]], ["richman"])
                    by_name = await lst.list_users(s, q="Бедн", now=NOW)
                    self.assertEqual(by_name["items"][0]["first_name"], "Бедный")
                    by_id = await lst.list_users(s, q=str(poor.id), now=NOW)
                    self.assertEqual(by_id["items"][0]["id"], poor.id)

                    default = await lst.list_users(s, now=NOW)
                    self.assertEqual(default["items"][0]["id"], opener.id)
                    self.assertEqual(default["items"][0]["open_withdraw_amount"], "0.2")

                    by_bal = await lst.list_users(s, sort="balance", order="desc", now=NOW)
                    bals = [D(x["balance"]) for x in by_bal["items"]]
                    self.assertEqual(bals, sorted(bals, reverse=True))

                    opened = await lst.list_users(s, has_open_withdraw=True, now=NOW)
                    self.assertEqual([x["id"] for x in opened["items"]], [opener.id])

                    signaled = await lst.list_users(s, has_signals=True, now=NOW)
                    ids = {x["id"] for x in signaled["items"]}
                    self.assertIn(flagged.id, ids)
                    self.assertGreaterEqual(next(x["warn_signal_count"] for x in signaled["items"] if x["id"] == flagged.id), 1)
                    clean = await lst.list_users(s, has_signals=False, now=NOW)
                    self.assertNotIn(flagged.id, {x["id"] for x in clean["items"]})

                    page = await lst.list_users(s, sort="balance", order="desc", limit=2, offset=0, now=NOW)
                    self.assertEqual(len(page["items"]), 2)
                    self.assertGreaterEqual(page["total"], 5)
                    dumped = json.dumps(default)
                    self.assertNotIn("telegram_id", dumped)
                    self.assertNotIn(ADDR_A, dumped)
            finally:
                await engine.dispose()

        run(body())


class HistoryListApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine, self.S = await _env()
        from app.db.session import get_db
        from app.main import app

        async def _db():
            async with self.S() as s:
                yield s

        app.dependency_overrides[get_db] = _db
        self.app = app
        self._debug = mock.patch.object(settings, "debug", True)
        self._debug.start()
        self._owners = mock.patch.object(roles.settings, "telegram_owner_ids", "")
        self._owners.start()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()
        self._debug.stop()
        self._owners.stop()
        await self.engine.dispose()

    async def _u(self, **kw):
        async with self.S() as s:
            u = await _user(s, **kw)
            await s.commit()
            return u.id, u.telegram_id

    @staticmethod
    def h(tg):
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    async def test_owner_only(self):
        uid, utg = await self._u()
        _aid, atg = await self._u(is_admin=True)
        _oid, otg = await self._u(is_owner=True)
        for url in (f"/api/v1/owner/users/{uid}/history", "/api/v1/owner/users"):
            self.assertEqual((await self.client.get(url, headers=self.h(utg))).status_code, 403)
            self.assertEqual((await self.client.get(url, headers=self.h(atg))).status_code, 403)
            r = await self.client.get(url, headers=self.h(otg))
            self.assertEqual(r.status_code, 200, r.text)
            self.assertNotIn("telegram_id", r.text)
        r = await self.client.get("/api/v1/owner/users/999999/history", headers=self.h(otg))
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
