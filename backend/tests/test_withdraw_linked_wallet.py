"""Вывод только на привязанный кошелёк (настройка `withdraw_limits.linked_wallet_only`, по умолчанию вкл).

Адреса в тестах — заведомо ненастоящие: сырой вид из повторяющегося байта, остальные формы считаются из него.
Адреса сравниваются по сырому виду: UQ, EQ, сырой и тестовые формы одного кошелька — один адрес.

Запуск из папки backend: python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from pytoniq_core import Address
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import withdraw as api
from app.core.messages import localize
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
# те же адреса в других формах: bounceable (EQ…) и тестовая сеть (0Q…)
EQ_A = Address(RAW_A).to_str(is_user_friendly=True, is_bounceable=True)
TEST_A = normalize_address(RAW_A, testnet=True)[1]
FREE = {"max_per_request_ton": "0", "daily_per_user_ton": "0", "cooldown_hours": 0}


class Base_(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.S() as s:
            s.add_all([User(telegram_id=7, balance=D("1000")), User(telegram_id=8, balance=D("1000"))])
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

    async def link(self, raw=RAW_A, tg=7, unlinked=False):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            s.add(UserWallet(
                user_id=u.id, address_raw=raw, address=normalize_address(raw)[1], network="mainnet",
                linked_at=NOW - timedelta(days=1), unlinked_at=NOW if unlinked else None,
            ))
            await s.commit()

    async def relink(self, raw, tg=7):
        """Как `link_wallet`: старая запись закрывается, появляется новая."""
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            old = await s.scalar(select(UserWallet).where(UserWallet.user_id == u.id, UserWallet.unlinked_at.is_(None)))
            old.unlinked_at = NOW
            await s.flush()
            s.add(UserWallet(user_id=u.id, address_raw=raw, address=normalize_address(raw)[1], network="mainnet", linked_at=NOW))
            await s.commit()

    async def ask(self, addr, amount="1", tg=7):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == tg))
            try:
                v = await w.create_request(s, user=u, amount=D(amount), wallet_address=addr, now=NOW)
                await s.commit()
                return v
            except Exception:
                await s.rollback()
                raise

    async def refused(self, addr, code, **kw):
        with self.assertRaises(w.WithdrawLimitError) as cm:
            await self.ask(addr, **kw)
        self.assertEqual(cm.exception.code, code)
        return str(cm.exception)

    async def count(self):
        async with self.S() as s:
            return await s.scalar(select(func.count()).select_from(WithdrawRequest))

    async def balance(self, tg=7):
        async with self.S() as s:
            return D((await s.scalar(select(User).where(User.telegram_id == tg))).balance)

    async def close_open(self):
        async with self.S() as s:
            for r in (await s.scalars(select(WithdrawRequest))).all():
                r.status = "paid"
            await s.commit()


class NoLinkedWallet(Base_):
    async def test_refused_with_clear_message_and_nothing_charged(self):
        await self.limits()
        msg = await self.refused(UQ_A, "no_linked_wallet")
        self.assertEqual(msg, "Чтобы вывести TON, сначала привяжите кошелёк в Профиле")
        self.assertEqual(await self.count(), 0)
        self.assertEqual(await self.balance(), D("1000"))

    async def test_default_is_on_when_setting_not_stored(self):
        await self.refused(UQ_A, "no_linked_wallet")

    async def test_unlinked_wallet_does_not_count(self):
        await self.limits()
        await self.link(unlinked=True)
        await self.refused(UQ_A, "no_linked_wallet")

    async def test_another_players_wallet_is_not_mine(self):
        await self.limits()
        await self.link(RAW_B, tg=8)
        await self.refused(UQ_B, "no_linked_wallet")  # у игрока 7 кошелька нет
        await self.link(RAW_A, tg=7)
        await self.refused(UQ_B, "wallet_mismatch")  # у него свой, а адрес — игрока 8


class LinkedWallet(Base_):
    async def test_same_wallet_passes_and_is_stored_canonical(self):
        await self.limits()
        await self.link()
        v = await self.ask(UQ_A, "3")
        self.assertEqual((v.status, v.wallet_address), ("pending", UQ_A))
        self.assertEqual(await self.balance(), D("997"))

    async def test_every_form_of_the_same_address_is_the_same_wallet(self):
        await self.limits()
        await self.link()
        for form in (UQ_A, EQ_A, RAW_A, TEST_A, f"  {EQ_A}  "):
            v = await self.ask(form)
            self.assertEqual(v.wallet_address, UQ_A)  # в заявке всегда канонический адрес кошелька
            await self.close_open()
        self.assertEqual(await self.count(), 5)

    async def test_other_address_refused_without_charge(self):
        await self.limits()
        await self.link()
        msg = await self.refused(UQ_B, "wallet_mismatch")
        self.assertEqual(msg, "Вывод возможен только на привязанный кошелёк")
        self.assertEqual(await self.count(), 0)
        self.assertEqual(await self.balance(), D("1000"))

    async def test_garbage_is_invalid_address_not_mismatch(self):
        await self.limits()
        await self.link()
        for bad in ("UQ123", "hello world, this is not an address", "0:zz"):
            with self.assertRaises(w.WithdrawError) as cm:
                await self.ask(bad)
            self.assertNotIsInstance(cm.exception, w.WithdrawLimitError)
            self.assertEqual(str(cm.exception), "Неверный адрес TON")

    async def test_single_changed_character_is_refused(self):
        await self.limits()
        await self.link()
        # одна подмена символа ломает контрольную сумму адреса → неверный адрес, но не чужой кошелёк
        bad = UQ_A[:-1] + ("A" if UQ_A[-1] != "A" else "B")
        with self.assertRaises(w.WithdrawError):
            await self.ask(bad)
        self.assertEqual(await self.count(), 0)


class Relink(Base_):
    async def test_open_request_keeps_its_address_after_relink(self):
        await self.limits()
        await self.link(RAW_A)
        v = await self.ask(UQ_A)
        await self.relink(RAW_B)
        async with self.S() as s:
            req = await s.get(WithdrawRequest, v.id)
        self.assertEqual(req.wallet_address, UQ_A)  # заявка идёт на прежний адрес

    async def test_new_request_goes_only_to_the_new_wallet(self):
        await self.limits()
        await self.link(RAW_A)
        await self.ask(UQ_A)
        await self.close_open()
        await self.relink(RAW_B)
        await self.refused(UQ_A, "wallet_mismatch")  # старый больше не привязан
        v = await self.ask(UQ_B)
        self.assertEqual(v.wallet_address, UQ_B)


class SwitchOff(Base_):
    async def test_any_valid_address_without_linked_wallet(self):
        await self.limits(linked_wallet_only=False)
        v = await self.ask(UQ_B)
        self.assertEqual(v.wallet_address, UQ_B)

    async def test_free_address_even_with_other_linked_wallet(self):
        await self.limits(linked_wallet_only=False)
        await self.link(RAW_A)
        v = await self.ask(UQ_B)
        self.assertEqual(v.wallet_address, UQ_B)

    async def test_old_format_check_stays_when_off(self):
        await self.limits(linked_wallet_only=False)
        for bad in ("UQ123", RAW_B):  # прежний формат: только UQ/EQ из 48 символов; сырой вид — только в режиме «привязанный»
            with self.assertRaises(w.WithdrawError) as cm:
                await self.ask(bad)
            self.assertEqual(str(cm.exception), "Неверный адрес TON")


class Order(Base_):
    async def test_max_per_request_is_checked_before_wallet(self):
        await self.limits(max_per_request_ton="5")
        await self.refused(UQ_A, "max_per_request", amount="6")  # кошелька нет, но сумма отказывает раньше

    async def test_wallet_is_checked_before_open_request_and_cooldown(self):
        await self.limits(cooldown_hours=24)
        await self.link()
        await self.ask(UQ_A)
        await self.refused(UQ_B, "wallet_mismatch")  # чужой адрес — отказ по адресу, а не «есть открытая заявка»
        with self.assertRaises(w.WithdrawStateError):
            await self.ask(UQ_A)  # свой адрес — прежний порядок: открытая заявка

    async def test_cooldown_still_applies_to_linked_wallet(self):
        await self.limits(cooldown_hours=24)
        await self.link()
        await self.ask(UQ_A)
        await self.close_open()
        with self.assertRaises(w.WithdrawLimitError) as cm:
            await self.ask(UQ_A)
        self.assertEqual(cm.exception.code, "cooldown")


class ReadingTheSetting(unittest.TestCase):
    def test_default_and_missing_are_on(self):
        self.assertTrue(wl.DEFAULT["linked_wallet_only"])
        self.assertTrue(wl.user_limits(None).linked_wallet_only)
        self.assertTrue(wl.user_limits({}).linked_wallet_only)

    def test_only_explicit_false_turns_it_off(self):
        self.assertFalse(wl.user_limits({"linked_wallet_only": False}).linked_wallet_only)
        for junk in (True, "false", "no", 0, None, []):
            self.assertTrue(wl.user_limits({"linked_wallet_only": junk}).linked_wallet_only, junk)


class Texts(Base_):
    async def test_english(self):
        await self.limits()
        m = await self.refused(UQ_A, "no_linked_wallet")
        self.assertEqual(localize(m, "en"), "To withdraw TON, first link a wallet in Profile")
        await self.link()
        m = await self.refused(UQ_B, "wallet_mismatch")
        self.assertEqual(localize(m, "en"), "Withdrawals are only possible to your linked wallet")
        self.assertEqual(localize(m, "ru"), m)


class Http(Base_):
    async def post(self, addr, amount="1"):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == 7))
            return await api.create_withdraw(api.CreateBody(amount=D(amount), wallet_address=addr), user=u, db=s)

    async def limits_out(self):
        async with self.S() as s:
            u = await s.scalar(select(User).where(User.telegram_id == 7))
            return await api.withdraw_limits(user=u, db=s)

    async def test_statuses_are_400(self):
        await self.limits()
        with self.assertRaises(HTTPException) as cm:
            await self.post(UQ_A)
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("привяжите кошелёк", cm.exception.detail)
        await self.link()
        with self.assertRaises(HTTPException) as cm:
            await self.post(UQ_B)
        self.assertEqual(cm.exception.status_code, 400)
        out = await self.post(EQ_A)
        self.assertEqual(out.wallet_address, UQ_A)

    async def test_limits_endpoint_tells_the_form(self):
        self.assertTrue((await self.limits_out()).linked_wallet_only)  # настройка не сохранена: вкл
        await self.limits(linked_wallet_only=False)
        out = await self.limits_out()
        self.assertFalse(out.linked_wallet_only)
        self.assertEqual(out.min_ton, D("0.2"))


if __name__ == "__main__":
    unittest.main()
