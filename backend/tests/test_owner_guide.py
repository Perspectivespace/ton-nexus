"""«Гид владельца»: числа из текущих настроек, доступ только владельцу и админам, без адресов.

Запуск из backend: python -m unittest tests.test_owner_guide
"""

from __future__ import annotations

import itertools
import json
import re
import unittest
from unittest import mock

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models.economy import EconomySetting
from app.models.user import User
from app.services import withdraw_limits as wl

_TG = itertools.count(97000)
OWNER = 97999
# Выдуманные адреса только для проверки, что сводка их не повторяет.
_ADDR = "UQ" + "C" * 46
_PAYOUT = "EQ" + "D" * 46
_WALLET_RE = re.compile(r"(UQ|EQ)[A-Za-z0-9_-]{46}")


class GuideApiTest(unittest.IsolatedAsyncioTestCase):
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
        for target, name, value in ((settings, "debug", True), (settings, "telegram_owner_ids", str(OWNER))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def _get(self, tg: int):
        return await self.client.get("/api/v1/owner-guide", headers={"X-Telegram-Init-Data": f"dev:{tg}"})

    async def _make_admin(self, tg: int):
        r = await self._get(tg)  # создаёт пользователя
        self.assertEqual(r.status_code, 403)
        async with self.S() as s:
            await s.execute(update(User).where(User.telegram_id == tg).values(is_admin=True))
            await s.commit()

    async def test_auth_required(self):
        with mock.patch.object(settings, "debug", False):
            r = await self.client.get("/api/v1/owner-guide")
            self.assertEqual(r.status_code, 401)

    async def test_player_forbidden_owner_and_admin_allowed(self):
        r = await self._get(next(_TG))
        self.assertEqual(r.status_code, 403)
        r = await self._get(OWNER)
        self.assertEqual(r.status_code, 200, r.text)
        admin = next(_TG)
        await self._make_admin(admin)
        r = await self._get(admin)
        self.assertEqual(r.status_code, 200, r.text)

    async def test_defaults_and_no_addresses(self):
        async with self.S() as s:
            s.add(EconomySetting(key="ton_deposits", value_json=json.dumps(
                {"enabled": True, "project_address": _ADDR, "min_ton": "0.1", "poll_seconds": 15})))
            await s.commit()
        r = await self._get(OWNER)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.text
        self.assertNotIn(_ADDR, body)
        self.assertNotIn(_PAYOUT, body)
        self.assertIsNone(_WALLET_RE.search(body))
        self.assertNotIn("project_address", body)
        self.assertNotIn("payout_wallet", body)
        data = r.json()
        self.assertEqual(set(data), {"deposit", "payout", "withdraw", "miner", "daily", "settings"})
        self.assertEqual(data["deposit"], {"enabled": True, "min_ton": "0.1"})
        self.assertEqual(data["payout"], {"enabled": False})
        w = data["withdraw"]
        self.assertEqual(w["min_ton"], "0.2")
        self.assertEqual(w["max_per_request_ton"], str(wl.DEFAULT["max_per_request_ton"]))
        self.assertEqual(w["daily_per_user_ton"], str(wl.DEFAULT["daily_per_user_ton"]))
        self.assertEqual(w["cooldown_hours"], wl.DEFAULT["cooldown_hours"])
        self.assertEqual(w["linked_wallet_only"], wl.DEFAULT["linked_wallet_only"])
        self.assertEqual(w["review_threshold_ton"], str(wl.DEFAULT["review_threshold_ton"]))
        self.assertEqual(w["mode"], "manual")
        self.assertEqual(data["miner"]["ton_per_hour"], "0.00013889")
        self.assertEqual(data["daily"]["day_1"]["ton"], "0.0003")
        self.assertEqual(data["daily"]["day_7"], {"ton": "0.0015", "xp": 25, "focus": 1})
        self.assertEqual(len(data["daily"]), 7)

    async def test_owner_values_are_read(self):
        rows = [
            ("min_withdraw_ton", {"ton": "1.25"}),
            ("withdraw_limits", {**wl.DEFAULT, "max_per_request_ton": "30", "daily_per_user_ton": "12",
                                 "cooldown_hours": 6, "linked_wallet_only": False, "review_threshold_ton": "7"}),
            ("miner_base_rate", {"ton_per_hour": "0.0002"}),
            ("ton_deposits", {"enabled": False, "project_address": "", "min_ton": "0.5", "poll_seconds": 15}),
        ]
        async with self.S() as s:
            for key, value in rows:
                s.add(EconomySetting(key=key, value_json=json.dumps(value)))
            await s.commit()
        data = (await self._get(OWNER)).json()
        self.assertEqual(data["withdraw"]["min_ton"], "1.25")
        self.assertEqual(data["withdraw"]["max_per_request_ton"], "30")
        self.assertEqual(data["withdraw"]["daily_per_user_ton"], "12")
        self.assertEqual(data["withdraw"]["cooldown_hours"], 6)
        self.assertFalse(data["withdraw"]["linked_wallet_only"])
        self.assertEqual(data["withdraw"]["review_threshold_ton"], "7")
        self.assertEqual(data["miner"]["ton_per_hour"], "0.0002")
        self.assertEqual(data["deposit"], {"enabled": False, "min_ton": "0.5"})

    async def test_all_settings_for_guide(self):
        async with self.S() as s:
            s.add(EconomySetting(key="ton_deposits", value_json=json.dumps(
                {"enabled": True, "project_address": _ADDR, "min_ton": "0.3", "poll_seconds": 20})))
            s.add(EconomySetting(key="ton_payouts", value_json=json.dumps({"enabled": True, "payout_wallet": _PAYOUT})))
            s.add(EconomySetting(key="miner_base_rate", value_json=json.dumps({"ton_per_hour": "0.0002"})))
            await s.commit()
        r = await self._get(OWNER)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(_WALLET_RE.search(r.text))
        self.assertNotIn("project_address", r.text)
        self.assertNotIn("payout_wallet", r.text)
        st = r.json()["settings"]
        from app.services.economy_admin import INTERNAL_KEYS
        from app.services.economy_seed import DEFAULTS
        self.assertEqual(set(st), (set(DEFAULTS) - set(INTERNAL_KEYS)) | {"withdraw_limits"})
        self.assertEqual(st["ton_deposits"], {"enabled": True, "min_ton": "0.3", "poll_seconds": 20, "address_set": True})
        self.assertTrue(st["ton_payouts"]["address_set"])
        self.assertEqual(st["miner_base_rate"], {"ton_per_hour": "0.0002"})
        self.assertEqual(st["upgrade_base_cost"], {"ton": "0.02"})
        self.assertNotIn("global_daily_ton", st["withdraw_limits"])
        self.assertEqual(st["withdraw_limits"]["cooldown_hours"], 24)
        self.assertNotIn("start_at", st["achievements"])
        self.assertEqual(st["achievements"]["manual_from_ton"], "10")
        self.assertIn("pool_ton", st["achievements"])
        for key in (
            "miner_base_rate",
            "upgrade_base_cost",
            "upgrade_success_base_bp",
            "referral_reward",
            "task_tariff",
            "arena",
            "city_ads",
            "daily_rewards",
        ):
            self.assertIn(key, st)
        self.assertEqual(st["upgrade_success_base_bp"]["base"], 7500)
        self.assertEqual(st["referral_reward"]["ton"], "0.05")
        self.assertEqual(st["task_tariff"]["visit"]["commission_bp"], 1000)
        self.assertEqual(st["arena"]["commission_bp"], 1000)
        self.assertIn("prices", st["city_ads"])
        self.assertIn("spots", st["city_ads"])
        admin = next(_TG)
        await self._make_admin(admin)
        r = await self._get(admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(_WALLET_RE.search(r.text))

    async def test_old_city_ads_without_prices_and_short_daily(self):
        old_ads = {
            "min_level": 3,
            "min_days": 1,
            "max_days": 30,
            "body_max": 500,
            "spots": {
                "tower_line": {"price_day": "1", "enabled": True},
                "banner_sky": {"price_day": "0.5", "enabled": True},
                "banner_street": {"price_day": "0.5", "enabled": True},
                "neon_left": {"price_day": "0.3", "enabled": True},
                "neon_right": {"price_day": "0.3", "enabled": True},
            },
            "limits": {"line": {"title_max": 60}, "banner": {"title_max": 14, "subtitle_max": 18}, "neon": {"title_max": 12}},
        }
        short_daily = {
            "day_1": {"ton": "0.0003", "xp": 5},
            "day_2": {"ton": "0.00045", "xp": 8},
            "day_3": {"ton": "0.0006", "xp": 10},
            "day_7": {"ton": "0.0015", "xp": 25, "focus": 1},
        }
        async with self.S() as s:
            s.add(EconomySetting(key="city_ads", value_json=json.dumps(old_ads)))
            s.add(EconomySetting(key="daily_rewards", value_json=json.dumps(short_daily)))
            await s.commit()
        data = (await self._get(OWNER)).json()
        self.assertEqual(len(data["daily"]), 7)
        self.assertEqual(data["daily"]["day_4"]["ton"], "0.00075")
        ads = data["settings"]["city_ads"]
        self.assertEqual(ads["spots"]["tower_line"]["price_day"], "1")
        self.assertIn("prices", ads)
        self.assertEqual(ads["prices"]["line"]["price_day"], "1")
        self.assertEqual(ads["prices"]["facade_screen"]["price_day"], "1.5")
        self.assertEqual(len(data["settings"]["daily_rewards"]), 7)


if __name__ == "__main__":
    unittest.main()
