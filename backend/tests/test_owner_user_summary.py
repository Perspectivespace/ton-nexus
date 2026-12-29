"""Сводка игрока для владельца: GET /api/v1/owner/users/{id}/summary.

Доступ только владельцу, разбивка дохода, неизвестный тип → прочее, сверка,
сигналы (срабатывает / нет), в ответе нет адресов кошельков.
SQLite в памяти. Запуск из backend: python -m unittest tests.test_owner_user_summary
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
from app.models.referral import ReferralReward
from app.models.secret_promo import PromoFailedAttempt
from app.models.task import Task, TaskSubmission
from app.models.user import User
from app.models.wallet import UserWallet
from app.models.withdraw import WithdrawRequest
from app.services import owner_user_summary as svc
from app.services import roles

D = Decimal
UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
_TG = itertools.count(91000)
# Синтетический raw-адрес только для тестов совпадения, не кошелёк проекта.
RAW_A = "0:" + "ab" * 32
ADDR_A = "UQ" + "A" * 46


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


async def _hist(s, user, *, op, amount, btype, at=None):
    s.add(
        BalanceHistory(
            user_id=user.id,
            operation_type=op,
            amount=D(amount),
            balance_type=btype,
            balance_after=D(user.balance),
            created_at=at or NOW,
        )
    )
    await s.flush()


def _codes(payload) -> set[str]:
    return {s["code"] for s in payload["signals"]}


def _group(payload, name) -> dict | None:
    for g in payload["income"]["groups"]:
        if g["group"] == name:
            return g
    return None


class SummaryServiceTest(unittest.TestCase):
    def test_income_groups_unknown_to_other_and_sums(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    u = await _user(s, balance=D("1.05"))
                    await _hist(s, u, op="credit", amount="0.40", btype="tasks")
                    await _hist(s, u, op="credit", amount="0.10", btype="partner")
                    await _hist(s, u, op="credit", amount="0.20", btype="referral")
                    await _hist(s, u, op="credit", amount="0.15", btype="miner")
                    await _hist(s, u, op="credit", amount="0.05", btype="prize_wheel")
                    await _hist(s, u, op="credit", amount="0.05", btype="daily")
                    await _hist(s, u, op="credit", amount="0.10", btype="promo")
                    await _hist(s, u, op="credit", amount="0.10", btype="achievement")
                    await _hist(s, u, op="credit", amount="0.10", btype="arena_prize")
                    await _hist(s, u, op="credit", amount="0.05", btype="task_refund")
                    await _hist(s, u, op="credit", amount="0.05", btype="mystery_bonus")
                    await _hist(s, u, op="debit", amount="0.10", btype="upgrade_burn")
                    await _hist(s, u, op="debit", amount="0.20", btype="withdraw")
                    await s.commit()
                    out = await svc.build_summary(s, u.id, now=NOW)
                    self.assertEqual(_group(out, "tasks")["amount"], "0.5")
                    self.assertEqual(_group(out, "tasks")["count"], 2)
                    self.assertEqual(_group(out, "referrals")["amount"], "0.2")
                    self.assertEqual(_group(out, "miner")["amount"], "0.15")
                    self.assertEqual(_group(out, "wheel")["amount"], "0.05")
                    self.assertEqual(_group(out, "daily")["amount"], "0.05")
                    self.assertEqual(_group(out, "promo")["amount"], "0.1")
                    self.assertEqual(_group(out, "achievements")["amount"], "0.1")
                    self.assertEqual(_group(out, "arena")["amount"], "0.1")
                    self.assertEqual(_group(out, "refunds")["amount"], "0.05")
                    self.assertEqual(_group(out, "other")["amount"], "0.05")
                    self.assertEqual(out["income"]["expenses"]["amount"], "0.1")
                    self.assertEqual(out["income"]["withdrawals"]["amount"], "0.2")
                    self.assertFalse(out["reconciliation"]["mismatch"])
                    self.assertEqual(out["reconciliation"]["ledger_sum"], "1.05")
                    self.assertEqual(out["reconciliation"]["current"], "1.05")
            finally:
                await engine.dispose()

        run(body())

    def test_reconciliation_match_and_mismatch(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    ok = await _user(s, balance=D("0.30"))
                    await _hist(s, ok, op="credit", amount="0.50", btype="daily")
                    await _hist(s, ok, op="debit", amount="0.20", btype="withdraw")
                    bad = await _user(s, balance=D("0.20"))
                    await _hist(s, bad, op="credit", amount="0.50", btype="miner")
                    await s.commit()
                    good = await svc.build_summary(s, ok.id, now=NOW)
                    self.assertFalse(good["reconciliation"]["mismatch"])
                    self.assertEqual(good["reconciliation"]["ledger_sum"], "0.3")
                    self.assertNotIn("ledger_mismatch", _codes(good))
                    bad_out = await svc.build_summary(s, bad.id, now=NOW)
                    self.assertTrue(bad_out["reconciliation"]["mismatch"])
                    self.assertEqual(bad_out["reconciliation"]["difference"], "-0.3")
                    self.assertIn("ledger_mismatch", _codes(bad_out))
            finally:
                await engine.dispose()

        run(body())

    def test_header_inviter_and_open_withdraw(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    inv = await _user(s, username="inviter", first_name="Инна")
                    u = await _user(s, username="player", first_name="Пётр", referred_by_id=inv.id, balance=D("0"))
                    s.add(
                        WithdrawRequest(
                            user_id=u.id,
                            amount=D("0.20"),
                            wallet_address=ADDR_A,
                            status="pending",
                        )
                    )
                    await s.commit()
                    out = await svc.build_summary(s, u.id, now=NOW)
                    self.assertEqual(out["user"]["id"], u.id)
                    self.assertEqual(out["user"]["username"], "player")
                    self.assertEqual(out["user"]["first_name"], "Пётр")
                    self.assertEqual(out["user"]["referred_by"]["id"], inv.id)
                    self.assertEqual(out["user"]["referred_by"]["username"], "inviter")
                    self.assertTrue(out["user"]["has_open_withdraw"])
                    self.assertEqual(out["user"]["balances"][0]["balance_type"], "ton")
                    dumped = json.dumps(out)
                    self.assertNotIn(ADDR_A, dumped)
                    self.assertNotIn("telegram_id", dumped)
            finally:
                await engine.dispose()

        run(body())

    def test_signal_referral_share(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    hot = await _user(s, balance=D("1"))
                    await _hist(s, hot, op="credit", amount="0.60", btype="referral")
                    await _hist(s, hot, op="credit", amount="0.40", btype="daily")
                    cold = await _user(s, balance=D("1"))
                    await _hist(s, cold, op="credit", amount="0.10", btype="referral")
                    await _hist(s, cold, op="credit", amount="0.90", btype="daily")
                    await s.commit()
                    self.assertIn("referral_share", _codes(await svc.build_summary(s, hot.id, now=NOW)))
                    self.assertNotIn("referral_share", _codes(await svc.build_summary(s, cold.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_invitees_inactive(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    inv = await _user(s, balance=D("0"))
                    awarded = NOW - timedelta(days=2)
                    quiet = await _user(s, referred_by_id=inv.id, last_seen_at=awarded - timedelta(hours=1))
                    quiet2 = await _user(s, referred_by_id=inv.id, last_seen_at=awarded - timedelta(hours=2))
                    live_inv = await _user(s, balance=D("0"))
                    live = await _user(s, referred_by_id=live_inv.id, last_seen_at=NOW)
                    live2 = await _user(s, referred_by_id=live_inv.id, last_seen_at=NOW)
                    for invitee, inviter in ((quiet, inv), (quiet2, inv), (live, live_inv), (live2, live_inv)):
                        s.add(
                            ReferralReward(
                                inviter_id=inviter.id,
                                invitee_id=invitee.id,
                                target_level=3,
                                amount_ton=D("0.05"),
                                awarded_at=awarded,
                            )
                        )
                    await s.commit()
                    self.assertIn("invitees_inactive", _codes(await svc.build_summary(s, inv.id, now=NOW)))
                    self.assertNotIn("invitees_inactive", _codes(await svc.build_summary(s, live_inv.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_invitee_burst(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    hot = await _user(s)
                    cold = await _user(s)
                    t0 = NOW - timedelta(hours=3)
                    for i in range(5):
                        await _user(s, referred_by_id=hot.id, created_at=t0 + timedelta(minutes=i * 10))
                    for i in range(4):
                        await _user(s, referred_by_id=cold.id, created_at=t0 + timedelta(hours=i * 10))
                    await s.commit()
                    self.assertIn("invitee_burst", _codes(await svc.build_summary(s, hot.id, now=NOW)))
                    self.assertNotIn("invitee_burst", _codes(await svc.build_summary(s, cold.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_self_review(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    author = await _user(s, is_ambassador=True)
                    invitee = await _user(s, referred_by_id=author.id)
                    stranger = await _user(s)
                    task = Task(
                        creator_id=author.id,
                        title="T",
                        description="D",
                        reward=D("0.1"),
                        total_slots=2,
                        status="active",
                    )
                    s.add(task)
                    await s.flush()
                    s.add(
                        TaskSubmission(
                            task_id=task.id,
                            user_id=invitee.id,
                            status="approved",
                            reviewed_by_id=author.id,
                            reviewed_at=NOW,
                        )
                    )
                    clean = await _user(s, is_ambassador=True)
                    worker = await _user(s)
                    task2 = Task(
                        creator_id=clean.id,
                        title="T2",
                        description="D",
                        reward=D("0.1"),
                        total_slots=2,
                        status="active",
                    )
                    s.add(task2)
                    await s.flush()
                    s.add(
                        TaskSubmission(
                            task_id=task2.id,
                            user_id=worker.id,
                            status="approved",
                            reviewed_by_id=clean.id,
                            reviewed_at=NOW,
                        )
                    )
                    # приглашённый одобряет пригласившего
                    inviter = await _user(s, is_ambassador=True)
                    reviewer = await _user(s, referred_by_id=inviter.id)
                    task3 = Task(
                        creator_id=inviter.id,
                        title="T3",
                        description="D",
                        reward=D("0.1"),
                        total_slots=2,
                        status="active",
                    )
                    s.add(task3)
                    await s.flush()
                    s.add(
                        TaskSubmission(
                            task_id=task3.id,
                            user_id=stranger.id,
                            status="approved",
                            reviewed_by_id=reviewer.id,
                            reviewed_at=NOW,
                        )
                    )
                    await s.commit()
                    self.assertIn("referral_self_review", _codes(await svc.build_summary(s, author.id, now=NOW)))
                    self.assertNotIn("referral_self_review", _codes(await svc.build_summary(s, clean.id, now=NOW)))
                    self.assertIn("referral_self_review", _codes(await svc.build_summary(s, reviewer.id, now=NOW)))
                    self.assertIn("referral_self_review", _codes(await svc.build_summary(s, inviter.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_fast_earn(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    young = await _user(s, created_at=NOW - timedelta(hours=10), balance=D("0.25"))
                    await _hist(s, young, op="credit", amount="0.25", btype="tasks")
                    old = await _user(s, created_at=NOW - timedelta(days=10), balance=D("0.25"))
                    await _hist(s, old, op="credit", amount="0.25", btype="tasks")
                    poor = await _user(s, created_at=NOW - timedelta(hours=10), balance=D("0.05"))
                    await _hist(s, poor, op="credit", amount="0.05", btype="tasks")
                    await s.commit()
                    self.assertIn("fast_earn", _codes(await svc.build_summary(s, young.id, now=NOW)))
                    self.assertNotIn("fast_earn", _codes(await svc.build_summary(s, old.id, now=NOW)))
                    self.assertNotIn("fast_earn", _codes(await svc.build_summary(s, poor.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_wallet_overlap_hides_addresses(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    a = await _user(s)
                    b = await _user(s)
                    lone = await _user(s)
                    s.add(UserWallet(user_id=a.id, address_raw=RAW_A, address=ADDR_A, network="mainnet"))
                    # второй аккаунт уже отвязал тот же адрес — активный уникален, история остаётся
                    s.add(
                        UserWallet(
                            user_id=b.id,
                            address_raw=RAW_A,
                            address=ADDR_A,
                            network="mainnet",
                            unlinked_at=NOW,
                        )
                    )
                    s.add(
                        UserWallet(
                            user_id=lone.id,
                            address_raw="0:" + "cd" * 32,
                            address="UQ" + "B" * 46,
                            network="mainnet",
                        )
                    )
                    await s.commit()
                    hot = await svc.build_summary(s, a.id, now=NOW)
                    cold = await svc.build_summary(s, lone.id, now=NOW)
                    self.assertIn("wallet_overlap", _codes(hot))
                    sig = next(x for x in hot["signals"] if x["code"] == "wallet_overlap")
                    self.assertEqual(sig["numbers"]["other_accounts"], 1)
                    self.assertNotIn("wallet_overlap", _codes(cold))
                    dumped = json.dumps(hot)
                    self.assertNotIn(RAW_A, dumped)
                    self.assertNotIn(ADDR_A, dumped)
                    self.assertNotIn(str(b.id), json.dumps(sig["numbers"]))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_promo_failures(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    hot = await _user(s)
                    cold = await _user(s)
                    for _ in range(5):
                        s.add(PromoFailedAttempt(user_id=hot.id, created_at=NOW))
                    for _ in range(4):
                        s.add(PromoFailedAttempt(user_id=cold.id, created_at=NOW))
                    await s.commit()
                    self.assertIn("promo_failures", _codes(await svc.build_summary(s, hot.id, now=NOW)))
                    self.assertNotIn("promo_failures", _codes(await svc.build_summary(s, cold.id, now=NOW)))
            finally:
                await engine.dispose()

        run(body())

    def test_signal_integrity_always_and_warn(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    mid = await _user(s, integrity=500, integrity_tier="neutral")
                    low = await _user(s, integrity=350, integrity_tier="unfriendly")
                    await s.commit()
                    mid_out = await svc.build_summary(s, mid.id, now=NOW)
                    low_out = await svc.build_summary(s, low.id, now=NOW)
                    mid_sig = next(x for x in mid_out["signals"] if x["code"] == "integrity")
                    low_sig = next(x for x in low_out["signals"] if x["code"] == "integrity")
                    self.assertEqual(mid_sig["severity"], "info")
                    self.assertEqual(mid_sig["numbers"]["score"], 500)
                    self.assertEqual(low_sig["severity"], "warn")
                    self.assertEqual(low_out["integrity"]["score"], 350)
            finally:
                await engine.dispose()

        run(body())

    def test_unknown_user(self):
        async def body():
            engine, sm = await _env()
            try:
                async with sm() as s:
                    with self.assertRaises(svc.UserNotFound):
                        await svc.build_summary(s, 999999, now=NOW)
            finally:
                await engine.dispose()

        run(body())


class SummaryApiTest(unittest.IsolatedAsyncioTestCase):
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
        url = f"/api/v1/owner/users/{uid}/summary"
        r = await self.client.get(url, headers=self.h(utg))
        self.assertEqual(r.status_code, 403)
        r = await self.client.get(url, headers=self.h(atg))
        self.assertEqual(r.status_code, 403)
        r = await self.client.get(url, headers=self.h(otg))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["user"]["id"], uid)
        self.assertIn("reconciliation", body)
        self.assertIn("income", body)
        self.assertIn("signals", body)
        r = await self.client.get("/api/v1/owner/users/999999/summary", headers=self.h(otg))
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
