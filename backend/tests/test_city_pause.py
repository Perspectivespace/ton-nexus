"""Пауза города: переключение владельцем и деплоером, 403 остальным, 503 на рабочих API."""

from __future__ import annotations

import itertools
import unittest
from unittest import mock

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User
from app.services import city_pause as cp
from app.services import alerts

_TG = itertools.count(9200001)
OWNER = 9100001
DEPLOYER = 9100002


class CityPauseUnitTest(unittest.TestCase):
    def test_defaults_open(self):
        self.assertEqual(cp.normalize(None)["paused"], False)
        self.assertEqual(cp.normalize({"paused": "yes"})["paused"], False)
        self.assertEqual(cp.defaults()["paused"], False)

    def test_reason_limit(self):
        with self.assertRaises(cp.CityPauseError):
            cp.normalize({"paused": True, "reason": "x" * (cp.REASON_MAX + 1)}, strict=True)
        ok = cp.normalize({"paused": True, "reason": "  ремонт  "}, strict=True)
        self.assertEqual(ok["reason"], "ремонт")

    def test_open_paths(self):
        self.assertTrue(cp.path_is_open("GET", "/api/v1/me"))
        self.assertTrue(cp.path_is_open("PUT", "/api/v1/me/lang"))
        self.assertTrue(cp.path_is_open("GET", "/api/v1/city-pause"))
        self.assertTrue(cp.path_is_open("PUT", "/api/v1/city-pause"))
        self.assertTrue(cp.path_is_open("GET", "/api/v1/health"))
        self.assertTrue(cp.path_is_open("POST", "/api/v1/support/internal/tickets/1/reply"))
        self.assertFalse(cp.path_is_open("GET", "/api/v1/miner"))
        self.assertFalse(cp.path_is_open("GET", "/api/v1/help"))
        self.assertFalse(cp.path_is_open("POST", "/api/v1/withdraw"))



class CityPauseApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        cp.reset_state()
        self.addCleanup(cp.reset_state)
        self.engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
        )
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
            (settings, "telegram_deployer_ids", str(DEPLOYER)),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    def _h(self, tg: int) -> dict[str, str]:
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    async def _ensure(self, tg: int, **flags) -> None:
        r = await self.client.get("/api/v1/me", headers=self._h(tg))
        self.assertEqual(r.status_code, 200, r.text)
        if flags:
            async with self.S() as s:
                await s.execute(update(User).where(User.telegram_id == tg).values(**flags))
                await s.commit()

    async def test_default_open_and_me_status(self):
        tg = next(_TG)
        r = await self.client.get("/api/v1/me", headers=self._h(tg))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["city_paused"])
        self.assertEqual(body["city_pause_reason"], "")
        st = await self.client.get("/api/v1/city-pause", headers=self._h(tg))
        self.assertEqual(st.status_code, 200)
        self.assertFalse(st.json()["paused"])
        miner = await self.client.get("/api/v1/miner", headers=self._h(tg))
        self.assertNotEqual(miner.status_code, 503)

    async def test_owner_and_deployer_can_toggle(self):
        await self._ensure(OWNER)
        await self._ensure(DEPLOYER)
        r = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": True, "reason": "техработы"},
            headers=self._h(OWNER),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["paused"])
        self.assertEqual(r.json()["reason"], "техработы")
        self.assertTrue(r.json()["can_toggle"])

        r2 = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": False, "reason": ""},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertFalse(r2.json()["paused"])

        r3 = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": True, "reason": "снова"},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(r3.status_code, 200, r3.text)
        self.assertTrue(r3.json()["paused"])

    async def test_player_admin_ambassador_cannot_toggle(self):
        player = next(_TG)
        admin = next(_TG)
        ambassador = next(_TG)
        await self._ensure(player)
        await self._ensure(admin, is_admin=True)
        await self._ensure(ambassador, is_ambassador=True)
        for tg in (player, admin, ambassador):
            r = await self.client.put(
                "/api/v1/city-pause",
                json={"paused": True, "reason": "нет"},
                headers=self._h(tg),
            )
            self.assertEqual(r.status_code, 403, r.text)

    async def test_paused_blocks_player_and_admin_but_not_owner_deployer(self):
        player = next(_TG)
        admin = next(_TG)
        ambassador = next(_TG)
        await self._ensure(OWNER)
        await self._ensure(DEPLOYER)
        await self._ensure(player)
        await self._ensure(admin, is_admin=True)
        await self._ensure(ambassador, is_ambassador=True)

        r = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": True, "reason": "баг выплат"},
            headers=self._h(OWNER),
        )
        self.assertEqual(r.status_code, 200, r.text)

        for tg in (player, admin, ambassador):
            me = await self.client.get("/api/v1/me", headers=self._h(tg))
            self.assertEqual(me.status_code, 200, me.text)
            self.assertTrue(me.json()["city_paused"])
            self.assertEqual(me.json()["city_pause_reason"], "баг выплат")
            st = await self.client.get("/api/v1/city-pause", headers=self._h(tg))
            self.assertEqual(st.status_code, 200)
            self.assertTrue(st.json()["paused"])
            self.assertFalse(st.json()["can_toggle"])
            blocked = await self.client.get("/api/v1/miner", headers=self._h(tg))
            self.assertEqual(blocked.status_code, 503, blocked.text)
            self.assertEqual(blocked.json()["detail"], "city_paused")
            self.assertEqual(blocked.json()["reason"], "баг выплат")
            help_r = await self.client.get("/api/v1/help", headers=self._h(tg))
            self.assertEqual(help_r.status_code, 503)

        for tg in (OWNER, DEPLOYER):
            me = await self.client.get("/api/v1/me", headers=self._h(tg))
            self.assertEqual(me.status_code, 200)
            self.assertTrue(me.json()["city_paused"])
            miner = await self.client.get("/api/v1/miner", headers=self._h(tg))
            self.assertNotEqual(miner.status_code, 503, miner.text)
            self.assertNotEqual(miner.status_code, 403, miner.text)

        alerts.reset()
        self.addCleanup(alerts.reset)
        blocked = await self.client.get("/api/v1/miner", headers=self._h(player))
        self.assertEqual(blocked.status_code, 503)
        self.assertEqual(alerts._server_pending, 0)
        self.assertIsNone(alerts._server_last_alert_at)

        opened = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": False, "reason": ""},
            headers=self._h(OWNER),
        )
        self.assertEqual(opened.status_code, 200)
        miner = await self.client.get("/api/v1/miner", headers=self._h(player))
        self.assertNotEqual(miner.status_code, 503)

    async def test_reason_too_long_400(self):
        await self._ensure(OWNER)
        r = await self.client.put(
            "/api/v1/city-pause",
            json={"paused": True, "reason": "я" * (cp.REASON_MAX + 1)},
            headers=self._h(OWNER),
        )
        self.assertEqual(r.status_code, 400)

    async def test_city_pause_hidden_from_economy_catalog(self):
        await self._ensure(OWNER)
        r = await self.client.get("/api/v1/economy/settings", headers=self._h(OWNER))
        self.assertEqual(r.status_code, 200, r.text)
        keys = {row["key"] for row in r.json()}
        self.assertNotIn("city_pause", keys)
        self.assertNotIn("support_chat_topics", keys)
        self.assertNotIn("launch_checklist", keys)
