"""Тесты общего rate limit на мутирующие запросы API (/api/v1)."""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import time
import unittest
from unittest import mock
from urllib.parse import urlencode

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.economy import EconomySetting
from app.models.user import User
from app.services import economy_admin, rate_limit as rl, role_admin

_TG = itertools.count(9100001)
OWNER = 9000001
BOT_TOKEN = "123456:TEST_RATE_LIMIT_TOKEN"


def _make_signed_init_data(telegram_id: int, *, bot_token: str = BOT_TOKEN, auth_date: int | None = None) -> str:
    params = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "user": json.dumps({"id": telegram_id, "first_name": "Test"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(params)


class RateLimitUnitTest(unittest.TestCase):
    def test_classify_route(self):
        self.assertIsNone(rl.classify_route("GET", "/api/v1/miner"))
        self.assertIsNone(rl.classify_route("POST", "/health"))
        self.assertIsNone(rl.classify_route("POST", "/api/v1/support/internal/tickets/5/reply"))
        self.assertIsNone(rl.classify_route("POST", "/api/v1/support/internal/tickets/5/close"))
        self.assertIsNone(rl.classify_route("POST", "/api/v1/support/internal/reports/5/resolve"))
        self.assertIsNone(rl.classify_route("POST", "/api/v1/admin/deploy"))
        self.assertIsNone(rl.classify_route("POST", "/api/v1/admin/deploy/"))

        self.assertEqual(rl.classify_route("POST", "/api/v1/client-errors"), "client_errors")
        self.assertEqual(rl.classify_route("POST", "/api/v1/client-errors/"), "client_errors")
        self.assertEqual(rl.classify_route("DELETE", "/api/v1/client-errors/1"), "general")

        for p in (
            "/api/v1/withdraw",
            "/api/v1/deposits/check",
            "/api/v1/wallet/link",
            "/api/v1/wallet/unlink",
            "/api/v1/wallet/proof-payload",
            "/api/v1/tasks",
            "/api/v1/tasks/quote",
            "/api/v1/tasks/42/buy",
            "/api/v1/tasks/42/submit",
            "/api/v1/tasks/42/proof-upload",
            "/api/v1/tasks/42/reports",
            "/api/v1/city-ads",
            "/api/v1/city-ads/quote",
            "/api/v1/city-ads/images",
            "/api/v1/promo/create",
            "/api/v1/support/tickets",
        ):
            self.assertEqual(rl.classify_route("POST", p), "sensitive", p)

        self.assertEqual(rl.classify_route("POST", "/api/v1/miner/claim"), "general")
        self.assertEqual(rl.classify_route("PUT", "/api/v1/me/lang"), "general")
        self.assertEqual(rl.classify_route("PATCH", "/api/v1/tasks/10"), "general")

    def test_normalize_validation(self):
        self.assertEqual(rl.normalize({}), rl.DEFAULT)
        valid = rl.normalize({
            "enabled": False,
            "exempt_staff": False,
            "window_seconds": 10,
            "general_per_window": 0,
            "sensitive_per_window": 10000,
            "client_errors_per_window": 15,
        })
        self.assertEqual(valid["window_seconds"], 10)
        self.assertEqual(valid["general_per_window"], 0)
        self.assertEqual(valid["sensitive_per_window"], 10000)

        for bad in (
            "not-a-dict",
            {"enabled": "yes"},
            {"exempt_staff": 1},
            {"window_seconds": 9},
            {"window_seconds": 3601},
            {"window_seconds": True},
            {"window_seconds": 30.5},
            {"general_per_window": -1},
            {"sensitive_per_window": 10001},
            {"client_errors_per_window": False},
        ):
            with self.assertRaises(rl.RateLimitError, msg=repr(bad)):
                rl.normalize(bad)

    def test_sliding_window_and_prune(self):
        now = [1000.0]
        lim = rl.SlidingWindowLimiter(clock=lambda: now[0])
        self.assertIsNone(lim.check("general", "tg:1", 2, 60))
        now[0] = 1010.0
        self.assertIsNone(lim.check("general", "tg:1", 2, 60))
        now[0] = 1015.0
        retry = lim.check("general", "tg:1", 2, 60)
        self.assertEqual(retry, 45)
        # 0 disables bucket
        self.assertIsNone(lim.check("general", "tg:1", 0, 60))
        # after window expires, allowed again
        now[0] = 1061.0
        self.assertIsNone(lim.check("general", "tg:1", 2, 60))
        # stale keys pruned
        lim.check("general", "tg:stale", 5, 60)
        now[0] = 5000.0
        removed = lim.prune(now[0], max_age=3600)
        self.assertGreaterEqual(removed, 2)


class RateLimitApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        rl.reset_state()
        self.addCleanup(rl.reset_state)
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

        async def _db():
            async with self.S() as s:
                yield s

        app.dependency_overrides[get_db] = _db
        self.addCleanup(app.dependency_overrides.clear)
        for target, name, value in (
            (settings, "debug", True),
            (settings, "telegram_owner_ids", str(OWNER)),
            (settings, "telegram_bot_token", BOT_TOKEN),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def _set_cfg(self, **overrides):
        cfg = {**rl.DEFAULT, **overrides}
        async with self.S() as s:
            await economy_admin.set_setting(s, key=rl.KEY, value=cfg)
            await s.commit()

    async def test_general_and_sensitive_buckets_429_and_headers(self):
        await self._set_cfg(general_per_window=2, sensitive_per_window=1, window_seconds=60)
        tg = next(_TG)
        hdrs = {"X-Telegram-Init-Data": f"dev:{tg}"}

        # general: 2 allowed, 3rd -> 429
        for _ in range(2):
            r = await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=hdrs)
            self.assertEqual(r.status_code, 200, r.text)
        r = await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=hdrs)
        self.assertEqual(r.status_code, 429)
        body = r.json()
        self.assertEqual(body["detail"], "rate_limited")
        self.assertGreaterEqual(body["retry_after"], 1)
        self.assertEqual(r.headers.get("retry-after"), str(body["retry_after"]))

        # sensitive bucket is separate from general: 1 allowed, 2nd -> 429
        r1 = await self.client.post("/api/v1/wallet/proof-payload", headers=hdrs)
        self.assertNotEqual(r1.status_code, 429)
        r2 = await self.client.post("/api/v1/wallet/proof-payload", headers=hdrs)
        self.assertEqual(r2.status_code, 429)
        self.assertEqual(r2.json()["detail"], "rate_limited")

    async def test_zero_disables_bucket_and_enabled_false_disables_all(self):
        await self._set_cfg(general_per_window=0, sensitive_per_window=1)
        tg = next(_TG)
        hdrs = {"X-Telegram-Init-Data": f"dev:{tg}"}
        for _ in range(5):
            r = await self.client.put("/api/v1/me/lang", json={"lang": "en"}, headers=hdrs)
            self.assertEqual(r.status_code, 200)

        await self._set_cfg(enabled=False, general_per_window=1, sensitive_per_window=1)
        for _ in range(3):
            r = await self.client.post("/api/v1/wallet/proof-payload", headers=hdrs)
            self.assertNotEqual(r.status_code, 429)

    async def test_client_errors_keyed_by_ip(self):
        await self._set_cfg(client_errors_per_window=2)
        tg1, tg2 = next(_TG), next(_TG)
        payload = {"message": "boom", "kind": "error"}

        # Two different users from the SAME IP share the IP bucket
        r1 = await self.client.post(
            "/api/v1/client-errors", json=payload,
            headers={"X-Telegram-Init-Data": f"dev:{tg1}", "X-Forwarded-For": "198.51.100.10, 10.0.0.1"},
        )
        r2 = await self.client.post(
            "/api/v1/client-errors", json=payload,
            headers={"X-Telegram-Init-Data": f"dev:{tg2}", "X-Forwarded-For": "198.51.100.10"},
        )
        r3 = await self.client.post(
            "/api/v1/client-errors", json=payload,
            headers={"X-Telegram-Init-Data": f"dev:{tg2}", "X-Forwarded-For": "198.51.100.10"},
        )
        self.assertEqual(r1.status_code, 204)
        self.assertEqual(r2.status_code, 204)
        self.assertEqual(r3.status_code, 429)

        # Different IP still allowed
        r4 = await self.client.post(
            "/api/v1/client-errors", json=payload,
            headers={"X-Forwarded-For": "198.51.100.11"},
        )
        self.assertEqual(r4.status_code, 204)

    async def test_exclusions_never_rate_limited(self):
        await self._set_cfg(general_per_window=1, sensitive_per_window=1)
        for _ in range(4):
            r1 = await self.client.post("/api/v1/support/internal/tickets/999/reply", json={"text": "hi"})
            self.assertNotEqual(r1.status_code, 429)
            r2 = await self.client.post("/api/v1/admin/deploy")
            self.assertNotEqual(r2.status_code, 429)

    async def test_verified_init_data_vs_spoofed_fallback_to_ip(self):
        await self._set_cfg(general_per_window=1)
        tg = next(_TG)
        valid_init = _make_signed_init_data(tg)
        spoofed_init = valid_init[:-4] + "0000"

        with mock.patch.object(settings, "debug", False):
            # Verified initData keys by tg:<id> even across different IPs
            r1 = await self.client.put(
                "/api/v1/me/lang", json={"lang": "ru"},
                headers={"X-Telegram-Init-Data": valid_init, "X-Forwarded-For": "203.0.113.1"},
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            r2 = await self.client.put(
                "/api/v1/me/lang", json={"lang": "ru"},
                headers={"X-Telegram-Init-Data": valid_init, "X-Forwarded-For": "203.0.113.2"},
            )
            self.assertEqual(r2.status_code, 429)

            # Spoofed initData cannot consume another user's tg bucket; falls back to IP
            r3 = await self.client.put(
                "/api/v1/me/lang", json={"lang": "ru"},
                headers={"X-Telegram-Init-Data": spoofed_init, "X-Forwarded-For": "203.0.113.99"},
            )
            self.assertEqual(r3.status_code, 401)  # passed rate limit, rejected by auth
            r4 = await self.client.put(
                "/api/v1/me/lang", json={"lang": "ru"},
                headers={"X-Telegram-Init-Data": spoofed_init, "X-Forwarded-For": "203.0.113.99"},
            )
            self.assertEqual(r4.status_code, 429)  # IP bucket hit!

    async def test_exempt_staff_and_role_invalidation(self):
        await self._set_cfg(general_per_window=1, exempt_staff=True)
        owner_hdrs = {"X-Telegram-Init-Data": f"dev:{OWNER}"}
        # Env owner is exempt
        for _ in range(3):
            r = await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=owner_hdrs)
            self.assertEqual(r.status_code, 200)

        # Create normal user, promote to admin in DB
        admin_tg = next(_TG)
        admin_hdrs = {"X-Telegram-Init-Data": f"dev:{admin_tg}"}
        r = await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=admin_hdrs)
        self.assertEqual(r.status_code, 200)
        # Promote via role_admin so staff cache is invalidated
        async with self.S() as s:
            owner_u = (await s.execute(update(User).where(User.telegram_id == OWNER).values(is_owner=True)))
            del owner_u
            from sqlalchemy import select
            owner_obj = await s.scalar(select(User).where(User.telegram_id == OWNER))
            await role_admin.change_roles(s, owner_obj, admin_tg, is_admin_=True)
        for _ in range(3):
            r = await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=admin_hdrs)
            self.assertEqual(r.status_code, 200)

        # Turn exempt_staff off -> staff now rate limited
        await self._set_cfg(general_per_window=1, exempt_staff=False)
        rl.limiter.reset()
        self.assertEqual((await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=owner_hdrs)).status_code, 200)
        self.assertEqual((await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=owner_hdrs)).status_code, 429)

    async def test_owner_setting_save_validation_cache_invalidation_and_guide(self):
        owner_hdrs = {"X-Telegram-Init-Data": f"dev:{OWNER}"}
        # Invalid save -> 400
        bad = await self.client.put(
            "/api/v1/economy/settings/write_rate_limits",
            json={"value": {**rl.DEFAULT, "window_seconds": 5}},
            headers=owner_hdrs,
        )
        self.assertEqual(bad.status_code, 400)

        # Valid save -> 200 and immediately invalidates cache
        ok = await self.client.put(
            "/api/v1/economy/settings/write_rate_limits",
            json={"value": {**rl.DEFAULT, "general_per_window": 1}},
            headers=owner_hdrs,
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        tg = next(_TG)
        hdrs = {"X-Telegram-Init-Data": f"dev:{tg}"}
        self.assertEqual((await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=hdrs)).status_code, 200)
        self.assertEqual((await self.client.put("/api/v1/me/lang", json={"lang": "ru"}, headers=hdrs)).status_code, 429)

        # Owner guide surfaces write_rate_limits
        guide = await self.client.get("/api/v1/owner-guide", headers=owner_hdrs)
        self.assertEqual(guide.status_code, 200)
        self.assertEqual(guide.json()["settings"]["write_rate_limits"]["general_per_window"], 1)
