"""Тесты дашборда «Касса» (GET /api/v1/admin/kassa и services/kassa.py)."""

from __future__ import annotations

import asyncio
import json
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest import mock

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import admin as admin_api
from app.db.base import Base
from app.models.achievement import AchievementAward
from app.models.arena import ArenaEntry, ArenaRoom
from app.models.balance import BalanceHistory
from app.models.city_ad import CityAd, CityAdSpot
from app.models.deposit import TonDeposit
from app.models.economy import EconomySetting
from app.models.miner import Miner
from app.models.task import Task, TaskPurchase
from app.models.tower import TowerMonth, TowerMonthResult
from app.models.user import User
from app.models.withdraw import WithdrawRequest
from app.services import kassa, roles, ton_deposits as td

# Валидные синтетические адреса (0:<64 hex>) только для тестов нормализации и дедупликации
ADDR_A = "0:" + "11" * 32
ADDR_B = "0:" + "22" * 32


def run(coro):
    return asyncio.run(coro)


async def _make_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _set_setting(session, key: str, value):
    session.add(EconomySetting(key=key, value_json=json.dumps(value)))
    await session.flush()


class KassaPeriodTest(unittest.TestCase):
    def test_msk_boundaries(self):
        # 2026-12-24 01:30 MSK = 2026-12-23 22:30 UTC
        now = datetime(2026, 12, 23, 22, 30, tzinfo=timezone.utc)
        # Начало игровых суток 24.12 МСК = 23.12 21:00 UTC
        self.assertEqual(kassa.period_start_utc("today", now), datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc))
        # 7 дней включая сегодня = 18.12 00:00 МСК = 17.12 21:00 UTC
        self.assertEqual(kassa.period_start_utc("7d", now), datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc))
        # 30 дней включая сегодня = 25.11 00:00 МСК = 24.11 21:00 UTC
        self.assertEqual(kassa.period_start_utc("30d", now), datetime(2026, 11, 24, 21, 0, tzinfo=timezone.utc))
        self.assertIsNone(kassa.period_start_utc("all", now))


class KassaSummaryTest(unittest.TestCase):
    def setUp(self):
        kassa.reset_cache()

    def tearDown(self):
        kassa.reset_cache()

    def test_owner_only_auth(self):
        async def body():
            engine, sm = await _make_db()
            try:
                async with sm() as s:
                    regular = User(telegram_id=101, balance=Decimal("0"))
                    adm = User(telegram_id=102, is_admin=True, balance=Decimal("0"))
                    own = User(telegram_id=103, is_owner=True, balance=Decimal("0"))
                    s.add_all([regular, adm, own])
                    await s.commit()

                    with mock.patch.object(roles.settings, "telegram_owner_ids", ""):
                        with self.assertRaises(HTTPException) as cm1:
                            await admin_api.owner_kassa(period="7d", refresh=False, user=regular, db=s)
                        self.assertEqual(cm1.exception.status_code, 403)

                        with self.assertRaises(HTTPException) as cm2:
                            await admin_api.owner_kassa(period="7d", refresh=False, user=adm, db=s)
                        self.assertEqual(cm2.exception.status_code, 403)

                        res = await admin_api.owner_kassa(period="7d", refresh=False, user=own, db=s)
                        self.assertEqual(res["period"], "7d")
                        self.assertEqual(res["reserve"]["status"], "no_liabilities")
            finally:
                await engine.dispose()

        run(body())

    def test_full_aggregations_and_periods(self):
        async def body():
            engine, sm = await _make_db()
            try:
                now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)  # 15:00 MSK
                recent = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)  # today MSK
                old = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)  # >30d ago

                async with sm() as s:
                    u1 = User(telegram_id=1, balance=Decimal("12.5"))
                    u2 = User(telegram_id=2, balance=Decimal("7.5"))
                    u3 = User(telegram_id=3, balance=Decimal("0"))
                    s.add_all([u1, u2, u3])
                    await s.flush()

                    # Настройки: порог крупной заявки 10 TON
                    await _set_setting(s, "withdraw_limits", {"review_threshold_ton": "10"})
                    await _set_setting(s, "ton_wallet", {"network": "mainnet"})
                    await _set_setting(s, "ton_deposits", {"enabled": True, "project_address": ADDR_A})
                    await _set_setting(s, "ton_payouts", {"enabled": True, "payout_wallet": ADDR_B})

                    # Пополнения: 100 старо + 50 сегодня = 150 всего
                    s.add_all([
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("100"), balance_type="ton_deposit", balance_after=Decimal("100"), created_at=old),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("50"), balance_type="ton_deposit", balance_after=Decimal("150"), created_at=recent),
                        # Усиление майнера (доход)
                        BalanceHistory(user_id=u1.id, operation_type="debit", amount=Decimal("3"), balance_type="upgrade_burn", balance_after=Decimal("147"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="debit", amount=Decimal("4"), balance_type="upgrade_burn", balance_after=Decimal("143"), created_at=old),
                        # Выплаты игрокам
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("1.5"), balance_type="miner", balance_after=Decimal("144.5"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("0.2"), balance_type="daily", balance_after=Decimal("144.7"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("0.3"), balance_type="prize_wheel", balance_after=Decimal("145"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("0.5"), balance_type="promo", balance_after=Decimal("145.5"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("1"), balance_type="achievement", balance_after=Decimal("146.5"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("2"), balance_type="tower_prize", balance_after=Decimal("148.5"), created_at=recent),
                        BalanceHistory(user_id=u1.id, operation_type="credit", amount=Decimal("9"), balance_type="miner", balance_after=Decimal("157.5"), created_at=old),
                    ])

                    # Выводы: 30 paid (old), 10 paid (recent), 15 pending (large), 5 sending (not large), 8 rejected
                    s.add_all([
                        WithdrawRequest(user_id=u1.id, amount=Decimal("30"), wallet_address="UQtest1", status="paid", paid_at=old, created_at=old),
                        WithdrawRequest(user_id=u1.id, amount=Decimal("10"), wallet_address="UQtest1", status="paid", paid_at=recent, created_at=recent),
                        WithdrawRequest(user_id=u1.id, amount=Decimal("15"), wallet_address="UQtest1", status="pending", created_at=recent),
                        WithdrawRequest(user_id=u2.id, amount=Decimal("5"), wallet_address="UQtest2", status="sending", created_at=recent),
                        WithdrawRequest(user_id=u2.id, amount=Decimal("8"), wallet_address="UQtest2", status="rejected", created_at=recent),
                    ])

                    # Незачисленные пополнения
                    s.add_all([
                        TonDeposit(tx_hash="a" * 64, amount_ton=Decimal("0.05"), status="below_min"),
                        TonDeposit(tx_hash="b" * 64, amount_ton=Decimal("2.5"), status="unmatched"),
                        TonDeposit(tx_hash="c" * 64, amount_ton=Decimal("10"), status="credited"),
                    ])

                    # Задания: активное (escrow + комиссия + выплата платформы) и черновик (не должен идти в доход)
                    t1 = Task(
                        creator_id=u1.id, title="T1", description="d", reward=Decimal("1"), total_slots=5,
                        status="active", budget_locked=Decimal("4"),
                        creator_commission_nano=1_500_000_000, platform_payout_nano=500_000_000,
                        created_at=recent,
                    )
                    t_draft = Task(
                        creator_id=u1.id, title="D", description="d", reward=Decimal("1"), total_slots=5,
                        status="draft", budget_locked=Decimal("99"),
                        creator_commission_nano=9_000_000_000, platform_payout_nano=9_000_000_000,
                        created_at=recent,
                    )
                    s.add_all([t1, t_draft])
                    await s.flush()

                    # Партнёрская покупка
                    s.add(TaskPurchase(
                        task_id=t1.id, buyer_id=u2.id, partner_id=u1.id,
                        amount_nano=10_000_000_000, fee_nano=1_000_000_000, partner_nano=9_000_000_000,
                        fee_bp=1000, created_at=recent,
                    ))

                    # Реклама: 1 одобренная (доход 2 TON), 1 на модерации (удержание 3 TON)
                    spot = CityAdSpot(key="s1", format="banner", title="S1")
                    s.add(spot)
                    await s.flush()
                    s.add_all([
                        CityAd(
                            advertiser_id=u1.id, spot_id=spot.id, format="banner", title="Ad1", color="cyan",
                            status="approved", start_day=date(2026, 12, 24), end_day=date(2026, 12, 25), days=2,
                            price_day_nano=1_000_000_000, total_nano=2_000_000_000,
                            paid_nano=2_000_000_000, revenue_nano=2_000_000_000, moderated_at=recent, created_at=recent,
                        ),
                        CityAd(
                            advertiser_id=u2.id, spot_id=spot.id, format="banner", title="Ad2", color="cyan",
                            status="pending", start_day=date(2026, 12, 25), end_day=date(2026, 12, 27), days=3,
                            price_day_nano=1_000_000_000, total_nano=3_000_000_000,
                            paid_nano=3_000_000_000, revenue_nano=0, created_at=recent,
                        ),
                    ])

                    # Арена: завершённая с комиссией 0.5 TON + активная со ставкой в удержании 1.5 TON
                    r_fin = ArenaRoom(
                        room_type="1v1", status="finished", seats=2, stake_nano=5_000_000_000,
                        commission_bps=500, seed=1, seed_salt="s", seed_hash="h",
                        commission_nano=500_000_000, fill_deadline=recent, finished_at=recent, created_at=recent,
                    )
                    r_wait = ArenaRoom(
                        room_type="1v1", status="waiting", seats=2, stake_nano=1_500_000_000,
                        commission_bps=500, seed=2, seed_salt="s2", seed_hash="h2",
                        fill_deadline=recent, created_at=recent,
                    )
                    s.add_all([r_fin, r_wait])
                    await s.flush()
                    s.add(ArenaEntry(room_id=r_wait.id, user_id=u1.id, held_nano=1_500_000_000, status="held"))

                    # Майнер: несданный доход 0.4 TON
                    s.add(Miner(user_id=u1.id, pending_reward=Decimal("0.4")))

                    # Достижения: 1 pending на 2.5 TON, 1 paid на 1 TON
                    s.add_all([
                        AchievementAward(user_id=u1.id, branch="miner", tier=10, ton=Decimal("2.5"), status="pending"),
                        AchievementAward(user_id=u1.id, branch="miner", tier=5, ton=Decimal("1"), status="paid"),
                    ])

                    # Призы Башни: 1 pending 1.1 TON, 1 flagged 0.5 TON, 1 paid 2 TON
                    tm = TowerMonth(month=date(2026, 11, 1), status="closed", prize_cfg={}, closed_at=recent)
                    s.add(tm)
                    await s.flush()
                    s.add_all([
                        TowerMonthResult(tower_month_id=tm.id, user_id=u1.id, place=1, score=100, amount=Decimal("1.1"), status="pending"),
                        TowerMonthResult(tower_month_id=tm.id, user_id=u2.id, place=2, score=90, amount=Decimal("0.5"), status="flagged"),
                        TowerMonthResult(tower_month_id=tm.id, user_id=u3.id, place=3, score=80, amount=Decimal("2"), status="paid"),
                    ])
                    await s.commit()

                    async def fake_bal(addr, net):
                        return 70_000_000_000 if addr == ADDR_A else 50_000_000_000

                    with mock.patch.object(kassa, "_fetch_address_balance_nano", side_effect=fake_bal):
                        today_res = await kassa.build_summary(s, period="today", now=now)
                        all_res = await kassa.build_summary(s, period="all", now=now)

                    # Деньги (today): deposits=50, paid=10, net=40; all-time internal = 150-40=110; onchain = 70+50=120; diff=+10
                    m = today_res["money"]
                    self.assertEqual(m["deposits_ton"], "50")
                    self.assertEqual(m["withdrawals_paid_ton"], "10")
                    self.assertEqual(m["net_flow_ton"], "40")
                    self.assertEqual(m["internal_balance_ton"], "110")
                    self.assertEqual(m["onchain_balance_ton"], "120")
                    self.assertEqual(m["diff_ton"], "10")
                    self.assertEqual(m["onchain"]["status"], "ok")
                    self.assertEqual(len(m["onchain"]["wallets"]), 2)
                    # Второй вызов в пределах 60 с должен взять кэш
                    self.assertFalse(today_res["money"]["onchain"]["cached"])
                    self.assertTrue(all_res["money"]["onchain"]["cached"])

                    # Безопасность: в JSON нет адресов кошельков
                    dumped = json.dumps(today_res)
                    self.assertNotIn(ADDR_A, dumped)
                    self.assertNotIn(ADDR_B, dumped)
                    self.assertNotIn("11111111", dumped)
                    self.assertNotIn("22222222", dumped)

                    # Доход (today): 1.5 + 1 + 2 + 0.5 + 3 = 8
                    inc = today_res["income"]
                    self.assertEqual(inc["task_commissions_ton"], "1.5")
                    self.assertEqual(inc["partner_fees_ton"], "1")
                    self.assertEqual(inc["city_ads_ton"], "2")
                    self.assertEqual(inc["arena_commission_ton"], "0.5")
                    self.assertEqual(inc["upgrade_burn_ton"], "3")
                    self.assertEqual(inc["total_ton"], "8")
                    # Доход (all): upgrade_burn += 4 -> total = 12
                    self.assertEqual(all_res["income"]["total_ton"], "12")

                    # Выплаты (today): 1.5 + 0.2 + 0.3 + 0.5 + 1 + 2 + 0.5 = 6
                    pay = today_res["payouts"]
                    self.assertEqual(pay["total_ton"], "6")
                    self.assertEqual(today_res["net_economy_ton"], "2")
                    # Выплаты (all): miner += 9 -> total = 15, net = 12 - 15 = -3
                    self.assertEqual(all_res["payouts"]["total_ton"], "15")
                    self.assertEqual(all_res["net_economy_ton"], "-3")

                    # Обязательства: 20 + 20 + 4 + 1.5 + 3 + 0.4 + 2.5 + 1.6 = 53
                    liab = today_res["liabilities"]
                    self.assertEqual(liab["user_balances_ton"], "20")
                    self.assertEqual(liab["withdraw_holds_ton"], "20")
                    self.assertEqual(liab["task_escrow_ton"], "4")
                    self.assertEqual(liab["arena_holds_ton"], "1.5")
                    self.assertEqual(liab["city_ads_holds_ton"], "3")
                    self.assertEqual(liab["miner_pending_ton"], "0.4")
                    self.assertEqual(liab["achievements_pending_ton"], "2.5")
                    self.assertEqual(liab["tower_prizes_unpaid_ton"], "1.6")
                    self.assertEqual(liab["total_ton"], "53")

                    # Очереди
                    q = today_res["queues"]
                    self.assertEqual(q["withdraw_pending_count"], 2)
                    self.assertEqual(q["withdraw_pending_ton"], "20")
                    self.assertEqual(q["withdraw_large_count"], 1)
                    self.assertEqual(q["deposits_unmatched_count"], 2)
                    self.assertEqual(q["deposits_unmatched_ton"], "2.55")

                    # Резерв: 120 / 53 * 100 = 226.4% -> ok, source=onchain
                    resv = today_res["reserve"]
                    self.assertEqual(resv["source"], "onchain")
                    self.assertEqual(resv["target_pct"], 110)
                    self.assertEqual(resv["ratio_pct"], 226.4)
                    self.assertEqual(resv["status"], "ok")
            finally:
                await engine.dispose()

        run(body())

    def test_onchain_dedup_cache_refresh_and_fallback(self):
        async def body():
            engine, sm = await _make_db()
            try:
                async with sm() as s:
                    u = User(telegram_id=50, balance=Decimal("100"))
                    s.add(u)
                    await s.flush()
                    s.add(BalanceHistory(
                        user_id=u.id, operation_type="credit", amount=Decimal("105"),
                        balance_type="ton_deposit", balance_after=Decimal("105"),
                    ))
                    # Оба кошелька указывают на один и тот же адрес
                    await _set_setting(s, "ton_wallet", {"network": "mainnet"})
                    await _set_setting(s, "ton_deposits", {"enabled": True, "project_address": ADDR_A})
                    await _set_setting(s, "ton_payouts", {"enabled": True, "payout_wallet": ADDR_A})
                    await s.commit()

                    calls = 0

                    async def fake_bal(addr, net):
                        nonlocal calls
                        calls += 1
                        return 95_000_000_000

                    with mock.patch.object(kassa, "_fetch_address_balance_nano", side_effect=fake_bal):
                        r1 = await kassa.build_summary(s, period="7d")
                        r2 = await kassa.build_summary(s, period="30d")
                        r3 = await kassa.build_summary(s, period="7d", refresh=True)

                    # Дедупликация: 1 кошелёк «Кошелёк проекта», сумма 95 (не 190!)
                    self.assertEqual(len(r1["money"]["onchain"]["wallets"]), 1)
                    self.assertEqual(r1["money"]["onchain"]["wallets"][0]["label"], "Кошелёк проекта")
                    self.assertEqual(r1["money"]["onchain_balance_ton"], "95")
                    # Кэш: r1 + r2 = 1 вызов, r3 с refresh=True = ещё 1 вызов (итого 2)
                    self.assertEqual(calls, 2)
                    self.assertFalse(r1["money"]["onchain"]["cached"])
                    self.assertTrue(r2["money"]["onchain"]["cached"])
                    self.assertFalse(r3["money"]["onchain"]["cached"])
                    # Резерв 95/100 = 95% -> low
                    self.assertEqual(r1["reserve"]["ratio_pct"], 95.0)
                    self.assertEqual(r1["reserve"]["status"], "low")

                    # При ошибке toncenter эндпоинт не падает и откатывается на internal (105/100 = 105% -> warn)
                    with mock.patch.object(kassa, "_fetch_address_balance_nano", side_effect=td.ToncenterError("timeout")):
                        r_err = await kassa.build_summary(s, period="7d", refresh=True)
                    self.assertEqual(r_err["money"]["onchain"]["status"], "unavailable")
                    self.assertIsNone(r_err["money"]["onchain_balance_ton"])
                    self.assertIsNone(r_err["money"]["diff_ton"])
                    self.assertEqual(r_err["reserve"]["source"], "internal")
                    self.assertEqual(r_err["reserve"]["ratio_pct"], 105.0)
                    self.assertEqual(r_err["reserve"]["status"], "warn")
            finally:
                await engine.dispose()

        run(body())


if __name__ == "__main__":
    unittest.main()
