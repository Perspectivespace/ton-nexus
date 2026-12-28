"""Сводка для «Помощи»: числа из настроек, без адресов и чужих id.

Запуск из backend: python -m unittest tests.test_help_facts
"""

from __future__ import annotations

import copy
import itertools
import json
import re
import unittest
from dataclasses import replace
from decimal import Decimal

from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models.economy import EconomySetting
from app.models.user import User
from app.services import arena_config
from app.services.help_facts import commission_percent
from app.services.task_tariff import DEFAULT as TARIFF_DEFAULT
from app.services.task_tariff import nano_to_ton
from app.services.ton_deposits import MAX_DEPOSIT_TON

_TG = itertools.count(94000)
# Выдуманные адреса только для проверки, что сводка их не повторяет.
_ADDR = "UQ" + "C" * 46
_PAYOUT = "EQ" + "D" * 46
_WALLET_RE = re.compile(r"(UQ|EQ)[A-Za-z0-9_-]{46}")
_FORBIDDEN_KEYS = ("address", "wallet", "memo", "telegram", "user_id", "username")


def _walk(obj, hits: list[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            low = str(key).lower()
            if low == "linked_wallet_only":  # флаг настройки, не адрес
                _walk(value, hits)
                continue
            for bad in _FORBIDDEN_KEYS:
                if bad in low:
                    hits.append(key)
            _walk(value, hits)
    elif isinstance(obj, list):
        for value in obj:
            _walk(value, hits)


class StakeAndPercentTest(unittest.TestCase):
    def test_stake_comes_from_room_table(self):
        self.assertEqual(arena_config.stake_nano(), 100_000_000)
        self.assertEqual({rt.stake_nano for rt in arena_config.ARENA_ROOMS.values()}, {arena_config.stake_nano()})

    def test_stake_rejects_split_rooms(self):
        a4 = arena_config.ARENA_ROOMS["a4"]
        fake = {"a4": a4, "a8": replace(a4, code="a8", stake_nano=a4.stake_nano + 10)}
        with mock.patch.object(arena_config, "ARENA_ROOMS", fake):
            with self.assertRaises(RuntimeError):
                arena_config.stake_nano()

    def test_percent_from_bp(self):
        self.assertEqual(commission_percent(1000), "10")
        self.assertEqual(commission_percent(1050), "10.5")
        self.assertEqual(commission_percent(1001), "10.01")
        self.assertEqual(commission_percent(0), "0")
        self.assertEqual(commission_percent(10000), "100")


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.db.session import get_db
        from app.main import app

        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

        async def _db():
            async with self.S() as s:
                yield s

        app.dependency_overrides[get_db] = _db
        self.addCleanup(app.dependency_overrides.clear)
        p = mock.patch.object(settings, "debug", True)
        p.start()
        self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def _get(self, tg: int):
        return await self.client.get("/api/v1/help", headers={"X-Telegram-Init-Data": f"dev:{tg}"})

    def _assert_clean(self, body: str, data: dict) -> None:
        hits: list[str] = []
        _walk(data, hits)
        self.assertEqual(hits, [])
        self.assertNotIn(_ADDR, body)
        self.assertNotIn(_PAYOUT, body)
        self.assertIsNone(_WALLET_RE.search(body))
        self.assertNotIn("project_address", body)
        self.assertNotIn("payout_wallet", body)

    async def test_auth_required(self):
        with mock.patch.object(settings, "debug", False):
            r = await self.client.get("/api/v1/help")
            self.assertEqual(r.status_code, 401)
            r = await self.client.get("/api/v1/help", headers={"X-Telegram-Init-Data": "query_id=x&hash=bad"})
            self.assertEqual(r.status_code, 401)

    async def test_defaults_and_no_addresses(self):
        tg = next(_TG)
        r = await self._get(tg)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self._assert_clean(r.text, data)
        self.assertEqual(set(data), {"deposit", "withdraw", "ads", "arena", "visit", "miner", "daily", "referral"})
        self.assertEqual(data["referral"], {"reward_ton": "0.05", "target_level": 3})
        self.assertEqual(
            data["miner"],
            {
                "base_rate_ton_per_hour": "0.00013889",
                "caps": {"power": 5, "capacity": 6, "acceleration": 20, "luck": 20, "stability": 25},
                "level_max": 76,
                "boost_base_ton": "0.02",
                "boost_step_ton": "0.015",
                "boost_chance_percent": "75",
            },
        )
        self.assertEqual(
            data["daily"],
            {
                "days": ["0.0003", "0.00045", "0.0006", "0.00075", "0.0009", "0.00105", "0.0015"],
                "min_ton": "0.0003",
                "max_ton": "0.0015",
                "week_total_ton": "0.00555",
            },
        )
        self.assertEqual(data["deposit"], {"enabled": False, "min_ton": "0.1", "max_ton": "10000"})
        self.assertEqual(data["deposit"]["max_ton"], format(MAX_DEPOSIT_TON, "f"))
        self.assertEqual(
            data["withdraw"],
            {
                "min_ton": "0.2",
                "max_per_request_ton": "50",
                "daily_per_user_ton": "20",
                "cooldown_hours": 24,
                "linked_wallet_only": True,
            },
        )
        self.assertNotIn("review", r.text)
        self.assertEqual(data["ads"]["min_level"], 1)
        self.assertEqual((data["ads"]["min_days"], data["ads"]["max_days"]), (1, 30))
        self.assertEqual(
            data["ads"]["price_per_day"],
            {"line": "1", "banner": "0.5", "neon": "0.3", "facade_screen": "1.5"},
        )
        self.assertEqual(
            data["arena"],
            {
                "commission_bp": 1000,
                "commission_percent": "10",
                "stake_ton": nano_to_ton(arena_config.stake_nano()),
                "fill_timeout_s": arena_config.FILL_TIMEOUT_S,
            },
        )
        self.assertEqual(data["arena"]["stake_ton"], "0.1")
        self.assertEqual(data["visit"], {"reward_ton": "0.01", "commission_bp": 1000, "commission_percent": "10"})
        async with self.S() as s:
            memo = await s.scalar(select(User.deposit_memo).where(User.telegram_id == tg))
        self.assertIsNone(memo)

    async def test_settings_override_and_hidden_address(self):
        tariff = copy.deepcopy(TARIFF_DEFAULT)
        tariff["visit"]["reward"] = "0.02"
        tariff["visit"]["commission_bp"] = 2500
        rows = [
            ("ton_deposits", {"enabled": True, "project_address": _ADDR, "min_ton": "0.4", "poll_seconds": 15}),
            ("ton_payouts", {"enabled": True, "payout_wallet": _PAYOUT}),
            ("min_withdraw_ton", {"ton": "1.25"}),
            ("arena", {"enabled": True, "commission_bp": 500}),
            (
                "city_ads",
                {
                    "min_level": 4,
                    "min_days": 2,
                    "max_days": 14,
                    "prices": {
                        "line": {"price_day": "2"},
                        "banner": {"price_day": "0.8"},
                        "neon": {"price_day": "0.4"},
                        "facade_screen": {"price_day": "3"},
                    },
                },
            ),
            ("task_tariff", tariff),
        ]
        async with self.S() as s:
            for key, value in rows:
                s.add(EconomySetting(key=key, value_json=json.dumps(value)))
            await s.commit()

        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self._assert_clean(r.text, data)
        self.assertEqual(data["deposit"]["enabled"], True)
        self.assertEqual(data["deposit"]["min_ton"], "0.4")
        self.assertEqual(data["deposit"]["max_ton"], "10000")
        self.assertEqual(data["withdraw"]["min_ton"], "1.25")
        self.assertEqual(data["arena"]["commission_bp"], 500)
        self.assertEqual(data["arena"]["commission_percent"], "5")
        self.assertEqual(data["ads"]["min_level"], 4)
        self.assertEqual((data["ads"]["min_days"], data["ads"]["max_days"]), (2, 14))
        self.assertEqual(
            data["ads"]["price_per_day"],
            {"line": "2", "banner": "0.8", "neon": "0.4", "facade_screen": "3"},
        )
        self.assertEqual(data["visit"], {"reward_ton": "0.02", "commission_bp": 2500, "commission_percent": "25"})
        self.assertEqual(data["miner"]["base_rate_ton_per_hour"], "0.00013889")
        self.assertEqual(data["daily"]["week_total_ton"], "0.00555")

        over = await self.client.get(
            "/api/v1/deposits/tx-payload",
            params={"amount": "10000.1"},
            headers={"X-Telegram-Init-Data": f"dev:{next(_TG)}"},
        )
        self.assertEqual(over.status_code, 400)
        self.assertIn("10000", data["deposit"]["max_ton"])

    async def _withdraw_with(self, value: dict) -> dict:
        async with self.S() as s:
            s.add(EconomySetting(key="withdraw_limits", value_json=json.dumps(value)))
            await s.commit()
        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        self._assert_clean(r.text, r.json())
        self.assertNotIn("review", r.text)
        self.assertNotIn("remaining", r.text)
        return r.json()["withdraw"]

    async def test_withdraw_custom_limits(self):
        w = await self._withdraw_with(
            {"max_per_request_ton": "12.5", "daily_per_user_ton": "30", "cooldown_hours": 6, "review_threshold_ton": "3"}
        )
        self.assertEqual(
            w,
            {
                "min_ton": "0.2",
                "max_per_request_ton": "12.5",
                "daily_per_user_ton": "30",
                "cooldown_hours": 6,
                "linked_wallet_only": True,
            },
        )

    async def test_withdraw_zero_means_off_and_any_wallet(self):
        w = await self._withdraw_with(
            {"max_per_request_ton": "0", "daily_per_user_ton": "0", "cooldown_hours": 0, "linked_wallet_only": False}
        )
        self.assertEqual(
            (w["max_per_request_ton"], w["daily_per_user_ton"], w["cooldown_hours"], w["linked_wallet_only"]),
            ("0", "0", 0, False),
        )

    async def test_stake_follows_the_one_function(self):
        with mock.patch("app.services.help_facts.stake_nano", return_value=200_000_000):
            r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["arena"]["stake_ton"], "0.2")
        self._assert_clean(r.text, r.json())

    async def test_miner_and_daily_follow_economy_settings(self):
        daily = {
            "day_1": {"ton": "0.001", "xp": 5},
            "day_2": {"ton": "0.002", "xp": 8},
            "day_3": {"ton": "0.003", "xp": 10},
            "day_4": {"ton": "0.004", "xp": 12},
            "day_5": {"ton": "0.005", "xp": 15},
            "day_6": {"ton": "0.006", "xp": 18},
            "day_7": {"ton": "0.010", "xp": 25, "focus": 1},
        }
        rows = [
            ("miner_base_rate", {"ton_per_hour": "0.0002"}),
            ("soft_caps", {"power": 8, "capacity": 9, "acceleration": 11, "luck": 12, "stability": 13}),
            ("upgrade_base_cost", {"ton": "0.07"}),
            ("upgrade_cost_scale", {"per_total_levels": "0.03"}),
            ("upgrade_success_base_bp", {"base": 6000, "min": 1500}),
            ("daily_rewards", daily),
        ]
        async with self.S() as s:
            for key, value in rows:
                s.add(EconomySetting(key=key, value_json=json.dumps(value)))
            await s.commit()

        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self._assert_clean(r.text, data)
        self.assertEqual(
            data["miner"],
            {
                "base_rate_ton_per_hour": "0.0002",
                "caps": {"power": 8, "capacity": 9, "acceleration": 11, "luck": 12, "stability": 13},
                "level_max": 53,
                "boost_base_ton": "0.07",
                "boost_step_ton": "0.03",
                "boost_chance_percent": "60",
            },
        )
        self.assertEqual(
            data["daily"],
            {
                "days": ["0.001", "0.002", "0.003", "0.004", "0.005", "0.006", "0.01"],
                "min_ton": "0.001",
                "max_ton": "0.01",
                "week_total_ton": "0.031",
            },
        )
        self.assertNotIn("review_threshold", r.text)
        self.assertNotIn("integrity", r.text)

    async def test_referral_follows_economy_settings(self):
        async with self.S() as s:
            s.add(EconomySetting(key="referral_reward", value_json=json.dumps({"ton": "0.12", "target_level": 5})))
            await s.commit()
        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self._assert_clean(r.text, data)
        self.assertEqual(data["referral"], {"reward_ton": "0.12", "target_level": 5})
        self.assertNotIn("invite_url", r.text)
        self.assertNotIn("ref_code", r.text)
        self.assertNotIn("invitee", r.text)

    async def test_referral_zero_reward_and_broken_setting(self):
        async with self.S() as s:
            s.add(EconomySetting(key="referral_reward", value_json=json.dumps({"ton": "0", "target_level": 4})))
            await s.commit()
        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["referral"], {"reward_ton": "0", "target_level": 4})

        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == "referral_reward"))
            row.value_json = json.dumps({"ton": "nope", "target_level": 1})
            await s.commit()
        broken = await self._get(next(_TG))
        self.assertEqual(broken.status_code, 200, broken.text)
        self.assertEqual(broken.json()["referral"], {"reward_ton": "0.05", "target_level": 3})
