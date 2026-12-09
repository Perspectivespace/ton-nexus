"""Лимиты вывода в форме игрока: `GET /withdraw/limits` отдаёт рассчитанное для игрока (issue #202).

Остаток на сегодня и конец паузы считаются той же логикой, что проверяет `create_request`:
засчитаны все заявки, кроме отклонённых; сутки по Москве. 0 у лимита — выключен.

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
from app.services import withdraw as w
from app.services import withdraw_limits as wl

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
WALLET = "UQ" + "A" * 46
UTC = timezone.utc
# 8 декабря 2026, 12:00 МСК = 09:00 UTC
NOON = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
# 9 декабря 2026, 00:00 МСК = 8 декабря 21:00 UTC
NEXT_RESET = datetime(2026, 12, 8, 21, 0, tzinfo=UTC)
OFF = {"max_per_request_ton": "0", "daily_per_user_ton": "0", "cooldown_hours": 0, "linked_wallet_only": False}


class FormLimits(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.S() as s:
            s.add(User(telegram_id=7, balance=D("1000")))
            s.add(User(telegram_id=8, balance=D("1000")))
            await s.commit()

    async def limits(self, **patch):
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == wl.KEY))
            val = json.dumps({**wl.DEFAULT, **OFF, **patch})
            if row:
                row.value_json = val
            else:
                s.add(EconomySetting(key=wl.KEY, value_json=val))
            await s.commit()

    async def history(self, amount, status, created_at, tg=7):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            s.add(WithdrawRequest(user_id=u.id, amount=D(str(amount)), wallet_address=WALLET, status=status, created_at=created_at))
            await s.commit()

    async def form(self, now=NOON, tg=7):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            return await w.player_limits(s, user_id=u.id, now=now)

    async def endpoint(self, tg=7):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            return await api.withdraw_limits(user=u, db=s)

    async def test_defaults_no_history(self):
        await self.limits(max_per_request_ton="50", daily_per_user_ton="20", cooldown_hours=24)
        p = await self.form()
        self.assertEqual(p.min_ton, D("0.2"))
        self.assertEqual(p.max_per_request, D("50"))
        self.assertEqual(p.daily_per_user, D("20"))
        self.assertEqual(p.remaining_today, D("20"))
        self.assertIsNone(p.cooldown_until)
        self.assertEqual(p.day_reset_at, NEXT_RESET)
        self.assertEqual(p.now, NOON)

    async def test_daily_partly_used_counts_non_rejected(self):
        await self.limits(daily_per_user_ton="20")
        await self.history(5, "paid", NOON - timedelta(hours=3))
        await self.history(3, "pending", NOON - timedelta(hours=1))
        await self.history(7, "rejected", NOON - timedelta(hours=2))  # отклонённая не считается
        await self.history(9, "paid", NOON - timedelta(days=1))  # вчера по МСК
        p = await self.form()
        self.assertEqual(p.remaining_today, D("12"))

    async def test_daily_exhausted_is_zero_not_negative(self):
        await self.limits(daily_per_user_ton="20")
        await self.history(25, "paid", NOON - timedelta(hours=3))  # владелец снизил лимит после заявки
        self.assertEqual((await self.form()).remaining_today, D("0"))

    async def test_daily_off_remaining_none(self):
        await self.limits(daily_per_user_ton="0")
        await self.history(5, "paid", NOON - timedelta(hours=3))
        self.assertIsNone((await self.form()).remaining_today)

    async def test_cooldown_active(self):
        await self.limits(cooldown_hours=24)
        last = NOON - timedelta(hours=2)
        await self.history(1, "paid", last)
        self.assertEqual((await self.form()).cooldown_until, last + timedelta(hours=24))

    async def test_cooldown_exactly_over_is_allowed(self):
        await self.limits(cooldown_hours=24)
        await self.history(1, "paid", NOON - timedelta(hours=24))
        self.assertIsNone((await self.form()).cooldown_until)

    async def test_cooldown_rejected_does_not_start_it(self):
        await self.limits(cooldown_hours=24)
        await self.history(1, "rejected", NOON - timedelta(hours=1))
        self.assertIsNone((await self.form()).cooldown_until)

    async def test_cooldown_off(self):
        await self.limits(cooldown_hours=0)
        await self.history(1, "paid", NOON - timedelta(hours=1))
        self.assertIsNone((await self.form()).cooldown_until)

    async def test_other_player_not_counted(self):
        await self.limits(daily_per_user_ton="20", cooldown_hours=24)
        await self.history(15, "paid", NOON - timedelta(hours=1), tg=8)
        p = await self.form()
        self.assertEqual(p.remaining_today, D("20"))
        self.assertIsNone(p.cooldown_until)

    async def test_day_boundary_msk(self):
        await self.limits(daily_per_user_ton="20")
        # 8 декабря 23:59 МСК — ещё те же сутки; 9 декабря 00:00 МСК — новые
        before = NEXT_RESET - timedelta(minutes=1)
        await self.history(6, "paid", before - timedelta(hours=5))
        self.assertEqual((await self.form(now=before)).remaining_today, D("14"))
        self.assertEqual((await self.form(now=NEXT_RESET)).remaining_today, D("20"))

    async def test_form_matches_enforcement(self):
        """Что показывает форма, то и пропускает сервер: остаток проходит, остаток + 0.1 — отказ."""
        await self.limits(daily_per_user_ton="20")
        await self.history(12, "paid", NOON - timedelta(days=2))  # давно: пауза не мешает
        p = await self.form()
        self.assertEqual(p.remaining_today, D("20"))
        await self.history(12, "paid", NOON - timedelta(hours=5))
        p = await self.form()
        self.assertEqual(p.remaining_today, D("8"))
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == 7))
            with self.assertRaises(w.WithdrawLimitError) as cm:
                await w.create_request(s, user=u, amount=D("8.1"), wallet_address=WALLET, now=NOON)
            self.assertEqual(cm.exception.code, "daily_cap")

    async def test_endpoint_returns_new_fields(self):
        await self.limits(max_per_request_ton="50", daily_per_user_ton="20", cooldown_hours=24)
        out = await self.endpoint()
        self.assertEqual(out.max_per_request_ton, D("50"))
        self.assertEqual(out.daily_per_user_ton, D("20"))
        self.assertEqual(out.remaining_today_ton, D("20"))
        self.assertIsNone(out.cooldown_until)
        self.assertIsNotNone(out.day_reset_at)
        self.assertIsNotNone(out.server_now)
        self.assertTrue(out.linked_wallet_only is False)


if __name__ == "__main__":
    unittest.main()
