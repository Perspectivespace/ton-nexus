"""Лимиты вывода на игрока в create_request: максимум за заявку, сумма за сутки (МСК), пауза.

Какие заявки считаются: все, кроме отклонённых (pending, sending, paid). Отклонённая вернула деньги
и ни в сутки, ни в паузу не входит. 0 у любого лимита — выключен.

«Только на привязанный кошелёк» здесь выключен (см. test_withdraw_linked_wallet.py): эти тесты — про суммы и паузы.

Запуск из папки backend: python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import withdraw as api
from app.core.messages import localize
from app.db.base import Base
from app.models import User, WithdrawRequest
from app.models.economy import EconomySetting
from app.services import gameday
from app.services import withdraw as w
from app.services import withdraw_limits as wl

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
WALLET = "UQ" + "A" * 46
UTC = timezone.utc
# 8 декабря 2026, 12:00 МСК = 09:00 UTC; сутки МСК 8 декабря начались 7 декабря в 21:00 UTC
NOON = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
DAY_START = datetime(2026, 12, 7, 21, 0, tzinfo=UTC)
OFF = {"max_per_request_ton": "0", "daily_per_user_ton": "0", "cooldown_hours": 0}


class Base_(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.S() as s:
            s.add(User(telegram_id=7, balance=D("1000")))
            await s.commit()

    async def limits(self, **patch):
        """Сохранить настройку: умолчания поверх патча (без проверки сервера — как будто записана раньше)."""
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == wl.KEY))
            val = json.dumps({**wl.DEFAULT, "linked_wallet_only": False, **patch})
            if row:
                row.value_json = val
            else:
                s.add(EconomySetting(key=wl.KEY, value_json=val))
            await s.commit()

    async def only_linked_off(self):
        async with self.S() as s:
            s.add(EconomySetting(key=wl.KEY, value_json=json.dumps({"linked_wallet_only": False})))
            await s.commit()

    async def history(self, amount, status, created_at):
        async with self.S() as s:
            u = await s.scalar(select(User))
            s.add(WithdrawRequest(user_id=u.id, amount=D(str(amount)), wallet_address=WALLET, status=status, created_at=created_at))
            await s.commit()

    async def ask(self, amount, now=NOON):
        async with self.S() as s:
            u = await s.scalar(select(User))
            try:
                v = await w.create_request(s, user=u, amount=D(str(amount)), wallet_address=WALLET, now=now)
                await s.commit()
                return v
            except Exception:
                await s.rollback()
                raise

    async def refused(self, amount, code, now=NOON):
        with self.assertRaises(w.WithdrawLimitError) as cm:
            await self.ask(amount, now)
        self.assertEqual(cm.exception.code, code)
        return str(cm.exception)

    async def count(self):
        async with self.S() as s:
            return await s.scalar(select(func.count()).select_from(WithdrawRequest))

    async def balance(self):
        async with self.S() as s:
            return D((await s.scalar(select(User))).balance)


class MaxPerRequest(Base_):
    async def test_exactly_at_cap_passes_just_over_fails(self):
        await self.limits(**{**OFF, "max_per_request_ton": "50"})
        msg = await self.refused("50.01", "max_per_request")
        self.assertEqual(msg, "Максимум за одну заявку — 50 TON")
        self.assertEqual(await self.count(), 0)
        self.assertEqual(await self.balance(), D("1000"))  # деньги не списаны
        await self.ask("50")
        self.assertEqual(await self.balance(), D("950"))

    async def test_zero_is_off(self):
        await self.limits(**OFF)
        await self.ask("500")

    async def test_min_is_checked_before_max(self):
        await self.limits(**{**OFF, "max_per_request_ton": "50"})
        with self.assertRaises(w.WithdrawError) as cm:
            await self.ask("0.1")
        self.assertNotIsInstance(cm.exception, w.WithdrawLimitError)


class DailyCap(Base_):
    async def test_exactly_at_cap_passes_just_over_fails(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        await self.history("12", "paid", NOON - timedelta(hours=2))
        msg = await self.refused("8.01", "daily_cap")
        self.assertIn("сегодня можно ещё 8 TON", msg)
        self.assertEqual(await self.count(), 1)
        await self.ask("8")  # ровно до потолка
        async with self.S() as s:  # закрыли открытую, чтобы сработало именно правило суток
            for r in (await s.scalars(select(WithdrawRequest).where(WithdrawRequest.status == "pending"))).all():
                r.status = "paid"
            await s.commit()
        msg = await self.refused("0.2", "daily_cap")  # осталось 0
        self.assertIn("сегодня можно ещё 0 TON", msg)

    async def test_pending_and_sending_count_but_rejected_does_not(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        await self.history("15", "rejected", NOON - timedelta(hours=3))
        await self.history("5", "paid", NOON - timedelta(hours=2))
        await self.ask("15")  # отклонённые 15 не в счёт: 5 + 15 = 20
        self.assertEqual(await self.count(), 3)

    async def test_sending_counts(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        await self.history("19", "sending", NOON - timedelta(hours=1))
        # открытая заявка — своё правило (одна на игрока), оно срабатывает раньше суток
        with self.assertRaises(w.WithdrawStateError):
            await self.ask("1")

    async def test_msk_day_boundary(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        # заявка в 23:59:00 по Москве 8 декабря (20:59 UTC)
        await self.history("20", "paid", datetime(2026, 12, 8, 20, 59, tzinfo=UTC))
        await self.refused("1", "daily_cap", now=datetime(2026, 12, 8, 20, 59, 59, tzinfo=UTC))  # 23:59:59 МСК — ещё те же сутки
        await self.ask("20", now=datetime(2026, 12, 8, 21, 0, 1, tzinfo=UTC))  # 00:00:01 МСК 9 декабря — новые сутки

    async def test_request_exactly_at_day_start_counts_for_that_day(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        await self.history("20", "paid", DAY_START)  # ровно 00:00 МСК
        await self.refused("1", "daily_cap")
        await self.history("1", "paid", DAY_START - timedelta(seconds=1))  # прошлые сутки — не в счёт

    async def test_yesterday_does_not_count(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        await self.history("20", "paid", DAY_START - timedelta(minutes=1))
        await self.ask("20")

    async def test_zero_is_off(self):
        await self.limits(**OFF)
        await self.history("900", "paid", NOON - timedelta(hours=1))
        await self.ask("50")

    async def test_other_users_do_not_count(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "20"})
        async with self.S() as s:
            other = User(telegram_id=8, balance=D("100"))
            s.add(other)
            await s.flush()
            s.add(WithdrawRequest(user_id=other.id, amount=D("20"), wallet_address=WALLET, status="paid", created_at=NOON - timedelta(hours=1)))
            await s.commit()
        await self.ask("20")


class Cooldown(Base_):
    async def test_expiry_edges(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        t = NOON - timedelta(hours=24) + timedelta(minutes=1)  # прошло 23 ч 59 мин
        await self.history("1", "paid", t)
        msg = await self.refused("1", "cooldown")
        self.assertIn("через 0 ч 1 мин", msg)
        self.assertIn("пауза 24 ч", msg)
        await self.ask("1", now=NOON + timedelta(minutes=1))  # ровно 24 ч — можно

    async def test_message_counts_remaining_hours_and_minutes(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        await self.history("1", "paid", NOON - timedelta(hours=1, minutes=30))
        msg = await self.refused("1", "cooldown")
        self.assertIn("через 22 ч 30 мин", msg)

    async def test_rejected_does_not_start_cooldown(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        await self.history("1", "rejected", NOON - timedelta(minutes=5))
        await self.ask("1")

    async def test_paid_starts_cooldown_from_created_at(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        await self.history("1", "paid", NOON - timedelta(hours=23))
        await self.refused("1", "cooldown")

    async def test_latest_non_rejected_counts(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        await self.history("1", "paid", NOON - timedelta(hours=30))
        await self.history("1", "rejected", NOON - timedelta(minutes=1))
        await self.ask("1")  # свежая отклонённая не мешает, прошлая оплаченная давно вышла

    async def test_zero_is_off(self):
        await self.limits(**OFF)
        await self.history("1", "paid", NOON - timedelta(seconds=1))
        await self.ask("1")

    async def test_open_request_gives_state_error_not_cooldown(self):
        await self.limits(**{**OFF, "cooldown_hours": 24})
        await self.history("1", "pending", NOON - timedelta(minutes=1))
        with self.assertRaises(w.WithdrawStateError):
            await self.ask("1")


class Interaction(Base_):
    async def test_daily_below_max_default_numbers(self):
        # принятые умолчания: максимум за заявку 50, в сутки 20 — действует меньший
        await self.limits()
        self.assertEqual((wl.DEFAULT["max_per_request_ton"], wl.DEFAULT["daily_per_user_ton"]), ("50", "20"))
        self.assertEqual(await self.refused("51", "max_per_request"), "Максимум за одну заявку — 50 TON")
        msg = await self.refused("30", "daily_cap")  # под максимумом, но выше суток
        self.assertIn("сегодня можно ещё 20 TON", msg)
        await self.ask("20")
        self.assertEqual(await self.balance(), D("980"))

    async def test_cooldown_checked_before_daily(self):
        await self.limits(**{**OFF, "cooldown_hours": 24, "daily_per_user_ton": "20"})
        await self.history("20", "paid", NOON - timedelta(hours=1))
        await self.refused("5", "cooldown")

    async def test_all_off_is_as_before(self):
        await self.limits(**OFF)
        await self.ask("999")

    async def test_defaults_when_setting_not_stored(self):
        # сохранено только «привязанный кошелёк — выкл»; остальное не записано: действуют умолчания (50 / 20 / 24 ч)
        await self.only_linked_off()
        await self.refused("21", "daily_cap")
        await self.ask("20")
        await self.history("0.2", "rejected", NOON)
        self.assertEqual(await self.count(), 2)

    async def test_default_cooldown_blocks_second_request_after_paid(self):
        await self.only_linked_off()
        await self.history("1", "paid", NOON - timedelta(hours=2))
        await self.refused("1", "cooldown")


class ReadingTheSetting(unittest.TestCase):
    def test_unreadable_fields_fall_back_to_defaults(self):
        lim = wl.user_limits({"max_per_request_ton": "abc", "daily_per_user_ton": "-5", "cooldown_hours": "x"})
        self.assertEqual((lim.max_per_request, lim.daily_per_user, lim.cooldown_hours), (D("50"), D("20"), 24))

    def test_values_and_zero(self):
        lim = wl.user_limits({"max_per_request_ton": "0", "daily_per_user_ton": "7.5", "cooldown_hours": 0})
        self.assertEqual((lim.max_per_request, lim.daily_per_user, lim.cooldown_hours), (D("0"), D("7.5"), 0))

    def test_missing_setting_is_defaults(self):
        self.assertEqual(wl.user_limits(None), wl.user_limits({}))

    def test_bool_cooldown_is_not_a_number(self):
        self.assertEqual(wl.user_limits({"cooldown_hours": True}).cooldown_hours, 24)


class Texts(Base_):
    async def test_english_texts(self):
        await self.limits(**{**OFF, "max_per_request_ton": "50", "daily_per_user_ton": "20"})
        m = await self.refused("51", "max_per_request")
        self.assertEqual(localize(m, "en"), "Maximum per withdrawal request is 50 TON")
        await self.history("12", "paid", NOON - timedelta(hours=2))
        m = await self.refused("21", "daily_cap")
        self.assertEqual(
            localize(m, "en"),
            "Daily withdrawal limit is 20 TON; you can withdraw 8 TON more today. The day ends at 00:00 Moscow time",
        )
        await self.limits(**{**OFF, "cooldown_hours": 24})
        m = await self.refused("1", "cooldown")  # оплаченная 2 ч назад
        self.assertEqual(
            localize(m, "en"),
            "A pause of 24 h is required between withdrawal requests. You can create a new one in 22 h 0 min",
        )

    async def test_russian_stays_russian_and_other_errors_translated(self):
        with self.assertRaises(w.WithdrawError) as cm:
            await self.ask("0.01")
        self.assertEqual(str(cm.exception), "Минимальный вывод — 0.2 TON")
        self.assertEqual(localize(str(cm.exception), "en"), "Minimum withdrawal is 0.2 TON")
        self.assertEqual(localize(str(cm.exception), "ru"), "Минимальный вывод — 0.2 TON")
        for ru, en in (
            ("Аккаунт заблокирован", "Your account is blocked"),
            ("Сумма должна быть больше 0", "The amount must be greater than 0"),
            ("У вас уже есть открытая заявка на вывод", "You already have an open withdrawal request"),
            ("Неверный адрес TON", "Invalid TON address"),
        ):
            self.assertEqual(localize(ru, "en"), en)

    async def test_bad_address_is_russian(self):
        async with self.S() as s:
            u = await s.scalar(select(User))
            with self.assertRaises(w.WithdrawError) as cm:
                await w.create_request(s, user=u, amount=D("1"), wallet_address="UQ123", now=NOON)
        self.assertEqual(str(cm.exception), "Неверный адрес TON")


class HttpMapping(Base_):
    async def post(self, amount):
        async with self.S() as s:
            u = await s.scalar(select(User))
            return await api.create_withdraw(api.CreateBody(amount=D(str(amount)), wallet_address=WALLET), user=u, db=s)

    async def test_statuses(self):
        await self.limits(**{**OFF, "max_per_request_ton": "5", "daily_per_user_ton": "6", "cooldown_hours": 24})
        with self.assertRaises(HTTPException) as cm:
            await self.post("5.5")
        self.assertEqual((cm.exception.status_code, cm.exception.detail), (400, "Максимум за одну заявку — 5 TON"))
        out = await self.post("5")
        self.assertEqual(out.status, "pending")
        # вторая: открытая заявка — 409
        with self.assertRaises(HTTPException) as cm:
            await self.post("1")
        self.assertEqual(cm.exception.status_code, 409)
        # закрыли как оплаченную: теперь пауза — 429
        async with self.S() as s:
            r = await s.scalar(select(WithdrawRequest))
            r.status = "paid"
            await s.commit()
        with self.assertRaises(HTTPException) as cm:
            await self.post("1")
        self.assertEqual(cm.exception.status_code, 429)
        self.assertIn("пауза 24 ч", cm.exception.detail)

    async def test_daily_cap_is_429(self):
        await self.limits(**{**OFF, "daily_per_user_ton": "6"})
        await self.history("5", "paid", gameday.day_start_of(gameday.now_utc()))
        with self.assertRaises(HTTPException) as cm:
            await self.post("2")
        self.assertEqual(cm.exception.status_code, 429)


class Untouched(unittest.TestCase):
    def test_limits_endpoint_fields(self):
        # старые поля на месте, новые добавлены в конец (форма вывода, issue #202)
        self.assertEqual(
            list(api.LimitsOut.model_fields),
            [
                "min_ton",
                "linked_wallet_only",
                "max_per_request_ton",
                "daily_per_user_ton",
                "remaining_today_ton",
                "cooldown_until",
                "day_reset_at",
                "server_now",
            ],
        )


if __name__ == "__main__":
    unittest.main()
