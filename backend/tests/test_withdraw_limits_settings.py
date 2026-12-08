"""Настройка «Лимиты вывода»: умолчания, проверка значений, перекрёстная проверка с min_withdraw_ton.

Запуск из папки backend: python -m unittest discover -s tests
Вывод в этом шаге не меняется: create_request настройку не читает (отдельный тест ниже).
"""

from __future__ import annotations

import inspect
import json
import unittest
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.economy import EconomySetting
from app.services import withdraw as w_svc
from app.services import withdraw_limits as wl
from app.services.economy_admin import SETTING_CATALOG, EconomyAdminError, list_settings, set_setting
from app.services.economy_seed import DEFAULTS


def D(x):
    return Decimal(str(x))


class DefaultsTest(unittest.TestCase):
    def test_accepted_defaults(self):
        self.assertEqual(
            wl.DEFAULT,
            {
                "mode": "manual",
                "review_threshold_ton": "10",
                "max_per_request_ton": "50",
                "daily_per_user_ton": "20",
                "global_daily_ton": "0",
                "global_cap_action": "refuse",
                "cooldown_hours": 24,
                "linked_wallet_only": True,
                "alerts_enabled": True,
                "alert_threshold_ton": "10",
            },
        )

    def test_seeded_and_default_is_valid(self):
        self.assertEqual(DEFAULTS[wl.KEY][0], wl.DEFAULT)
        self.assertEqual(wl.normalize(wl.DEFAULT, min_ton=D("0.2")), wl.DEFAULT)
        self.assertEqual(DEFAULTS["min_withdraw_ton"][0], {"ton": "0.2"})  # минимум остаётся прежним

    def test_in_catalog_under_withdraw_group(self):
        row = next(c for c in SETTING_CATALOG if c["key"] == wl.KEY)
        self.assertEqual(row["group"], "withdraw")

    def test_default_not_shared(self):
        self.assertIsNot(DEFAULTS[wl.KEY][0], wl.DEFAULT)


class NormalizeTest(unittest.TestCase):
    def bad(self, patch, text, **kw):
        with self.assertRaisesRegex(wl.WithdrawLimitsError, text):
            wl.normalize({**wl.DEFAULT, **patch}, **kw)

    def test_partial_object_filled_from_defaults(self):
        out = wl.normalize({"max_per_request_ton": "100"})
        self.assertEqual(out["max_per_request_ton"], "100")
        self.assertEqual(out["daily_per_user_ton"], "20")

    def test_key_order_is_stable(self):
        self.assertEqual(list(wl.normalize({"alert_threshold_ton": "5", "mode": "auto"})), list(wl.DEFAULT))

    def test_numbers_normalized_to_strings(self):
        out = wl.normalize({"max_per_request_ton": 50.5, "daily_per_user_ton": "20,0", "global_daily_ton": 0,
                            "review_threshold_ton": "10.500"})
        self.assertEqual(out["max_per_request_ton"], "50.5")
        self.assertEqual(out["daily_per_user_ton"], "20")
        self.assertEqual(out["global_daily_ton"], "0")
        self.assertEqual(out["review_threshold_ton"], "10.5")

    def test_zero_means_off_everywhere(self):
        z = {f: "0" for f in wl.TON_FIELDS}
        out = wl.normalize({**z, "cooldown_hours": 0}, min_ton=D("0.2"))
        self.assertTrue(all(out[f] == "0" for f in wl.TON_FIELDS))
        self.assertEqual(out["cooldown_hours"], 0)

    def test_rejects_non_finite_negative_and_garbage(self):
        for f in wl.TON_FIELDS:
            for v in ("NaN", "Infinity", "-Infinity", "-1", "abc", "", None, True, [], {}, "1e400000"):
                with self.subTest(field=f, value=v):
                    self.bad({f: v}, ".")
        self.bad({"max_per_request_ton": float("inf")}, "конечное")
        self.bad({"max_per_request_ton": float("nan")}, "конечное")

    def test_rejects_too_big_and_too_precise(self):
        self.bad({"global_daily_ton": "1000001"}, "не больше 1000000")
        self.bad({"max_per_request_ton": "0.0000000001"}, "9 знаков")
        wl.normalize({"max_per_request_ton": "1000000", "daily_per_user_ton": "0.000000001"})

    def test_mode_and_cap_action_choices(self):
        self.assertEqual(wl.normalize({"mode": "auto"})["mode"], "auto")  # хранится, не работает
        self.bad({"mode": "AUTO"}, "manual или auto")
        self.bad({"mode": None}, "manual или auto")
        self.assertEqual(wl.normalize({"global_cap_action": "hold"})["global_cap_action"], "hold")
        self.bad({"global_cap_action": "queue"}, "refuse или hold")

    def test_cooldown(self):
        self.assertEqual(wl.normalize({"cooldown_hours": "12"})["cooldown_hours"], 12)
        for v in (-1, 721, 1.5, "1.5", "x", True, None, ""):
            with self.subTest(v=v):
                self.bad({"cooldown_hours": v}, "Пауза")

    def test_toggles_must_be_booleans(self):
        out = wl.normalize({"linked_wallet_only": False, "alerts_enabled": False})
        self.assertFalse(out["linked_wallet_only"])
        self.assertFalse(out["alerts_enabled"])
        for f in ("linked_wallet_only", "alerts_enabled"):
            for v in ("true", 1, None):
                with self.subTest(f=f, v=v):
                    self.bad({f: v}, "вкл или выкл")

    def test_unknown_fields_and_non_object(self):
        self.bad({"typo_ton": "1"}, "лишние поля")
        with self.assertRaises(wl.WithdrawLimitsError):
            wl.normalize([])
        with self.assertRaises(wl.WithdrawLimitsError):
            wl.normalize(None)

    def test_caps_not_below_min(self):
        self.bad({"max_per_request_ton": "0.1"}, "меньше минимума", min_ton=D("0.2"))
        self.bad({"daily_per_user_ton": "0.1"}, "меньше минимума", min_ton=D("0.2"))
        self.bad({"global_daily_ton": "0.1"}, "меньше минимума", min_ton=D("0.2"))
        wl.normalize({"max_per_request_ton": "0.2"}, min_ton=D("0.2"))  # равно — можно
        wl.normalize({"max_per_request_ton": "0"}, min_ton=D("5"))  # 0 = выключено, не «меньше»
        wl.normalize({"max_per_request_ton": "0.1"})  # минимум неизвестен — не проверяем

    def test_accepted_defaults_are_allowed_even_though_daily_below_max(self):
        # Сергей принял умолчания: максимум за заявку 50, в сутки 20. Это не ошибка, но фактический максимум — 20.
        self.assertLess(D(wl.DEFAULT["daily_per_user_ton"]), D(wl.DEFAULT["max_per_request_ton"]))
        wl.normalize(wl.DEFAULT, min_ton=D("0.2"))


class MinTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(wl.normalize_min({"ton": "0.2"}), {"ton": "0.2"})
        self.assertEqual(wl.normalize_min({"ton": 1}), {"ton": "1"})
        self.assertEqual(wl.normalize_min({"ton": "0,5"}), {"ton": "0.5"})

    def test_invalid(self):
        for v in ("0", 0, "-1", "NaN", "Infinity", "abc", "", None, True, "0.0000000001", "1000001"):
            with self.subTest(v=v):
                with self.assertRaises(wl.WithdrawLimitsError):
                    wl.normalize_min({"ton": v})
        with self.assertRaises(wl.WithdrawLimitsError):
            wl.normalize_min({})
        with self.assertRaises(wl.WithdrawLimitsError):
            wl.normalize_min("0.2")

    def test_not_above_enabled_caps(self):
        lim = {**wl.DEFAULT, "max_per_request_ton": "5", "daily_per_user_ton": "0", "global_daily_ton": "0"}
        with self.assertRaisesRegex(wl.WithdrawLimitsError, "меньше минимума"):
            wl.normalize_min({"ton": "6"}, lim)
        self.assertEqual(wl.normalize_min({"ton": "5"}, lim), {"ton": "5"})

    def test_keeps_extra_keys(self):
        self.assertEqual(wl.normalize_min({"ton": "1", "note": "x"}), {"ton": "1", "note": "x"})


class NoEnforcementYet(unittest.TestCase):
    def test_create_request_does_not_read_limits(self):
        src = inspect.getsource(w_svc)
        self.assertNotIn("withdraw_limits", src)
        self.assertNotIn("global_daily", src)


class AdminFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False)
        self.addAsyncCleanup(self.engine.dispose)

    async def raw(self, s, key):
        row = await s.scalar(select(EconomySetting).where(EconomySetting.key == key))
        return json.loads(row.value_json) if row else None

    async def test_list_settings_seeds_defaults(self):
        async with self.S() as s:
            items = {i.key: i for i in await list_settings(s)}
            self.assertEqual(items[wl.KEY].value, wl.DEFAULT)
            self.assertEqual(items["min_withdraw_ton"].value, {"ton": "0.2"})

    async def test_set_and_read_back(self):
        async with self.S() as s:
            view = await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "max_per_request_ton": "100", "mode": "auto"})
            await s.commit()
            self.assertEqual(view.value["max_per_request_ton"], "100")
            self.assertEqual((await self.raw(s, wl.KEY))["mode"], "auto")

    async def test_old_row_without_new_fields_is_filled_on_list(self):
        async with self.S() as s:
            s.add(EconomySetting(key=wl.KEY, value_json=json.dumps({"mode": "manual"})))
            await s.commit()
            items = {i.key: i for i in await list_settings(s)}
            self.assertEqual(items[wl.KEY].value, wl.DEFAULT)

    async def test_invalid_rejected_and_not_saved(self):
        async with self.S() as s:
            with self.assertRaises(EconomyAdminError):
                await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "daily_per_user_ton": "-5"})
            with self.assertRaises(EconomyAdminError):
                await set_setting(s, key=wl.KEY, value="manual")
            self.assertIsNone(await self.raw(s, wl.KEY))

    async def test_cap_below_stored_min_rejected(self):
        async with self.S() as s:
            await set_setting(s, key="min_withdraw_ton", value={"ton": "1"})
            with self.assertRaisesRegex(EconomyAdminError, "меньше минимума"):
                await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "max_per_request_ton": "0.5"})
            await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "max_per_request_ton": "1"})

    async def test_cap_check_uses_default_min_when_not_stored(self):
        async with self.S() as s:
            with self.assertRaisesRegex(EconomyAdminError, "меньше минимума"):
                await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "global_daily_ton": "0.1"})  # минимум по умолчанию 0.2

    async def test_min_above_stored_cap_rejected(self):
        async with self.S() as s:
            await set_setting(s, key=wl.KEY, value={**wl.DEFAULT, "max_per_request_ton": "5", "daily_per_user_ton": "20"})
            with self.assertRaisesRegex(EconomyAdminError, "меньше минимума"):
                await set_setting(s, key="min_withdraw_ton", value={"ton": "6"})
            view = await set_setting(s, key="min_withdraw_ton", value={"ton": "5"})
            self.assertEqual(view.value, {"ton": "5"})

    async def test_min_validated_on_save(self):
        async with self.S() as s:
            for bad in ({"ton": "0"}, {"ton": "-1"}, {"ton": "NaN"}, {"ton": "x"}, {}):
                with self.subTest(bad=bad):
                    with self.assertRaises(EconomyAdminError):
                        await set_setting(s, key="min_withdraw_ton", value=bad)

    async def test_existing_bad_min_data_not_broken(self):
        # уже записанный нечитаемый минимум не мешает сохранять лимиты (проверка только при сохранении самого минимума)
        async with self.S() as s:
            s.add(EconomySetting(key="min_withdraw_ton", value_json=json.dumps({"ton": "oops"})))
            await s.commit()
            await set_setting(s, key=wl.KEY, value=wl.DEFAULT)
            s2 = (await self.raw(s, "min_withdraw_ton"))
            self.assertEqual(s2, {"ton": "oops"})

    async def test_existing_zero_min_is_readable_until_saved(self):
        async with self.S() as s:
            s.add(EconomySetting(key="min_withdraw_ton", value_json=json.dumps({"ton": "0"})))
            await s.commit()
            await set_setting(s, key=wl.KEY, value=wl.DEFAULT)  # min 0 — ничему не мешает
            self.assertEqual(await self.raw(s, "min_withdraw_ton"), {"ton": "0"})


if __name__ == "__main__":
    unittest.main()
