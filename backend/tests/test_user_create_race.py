"""Гонка первого входа: параллельные /me, /miner и /daily/status нового игрока.

Раньше два запроса одновременно не находили строку users и оба делали INSERT —
проигравший падал UniqueViolation telegram_id и отдавал 500.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from unittest import mock

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.miner import Miner
from app.models.user import User
from app.services import city_pause as cp
from app.services.economy_seed import seed_economy
from app.services.users import get_or_create_user

PG_URL = os.environ.get("TEST_PG_URL")
NEW_TG = 88001001
INVITER_TG = 88001002


class UserCreateRaceSqliteTest(unittest.IsolatedAsyncioTestCase):
    """Файл SQLite и отдельная сессия на запрос — как на стенде, без StaticPool."""

    async def asyncSetUp(self):
        cp.reset_state()
        self.addCleanup(cp.reset_state)
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        self.addCleanup(lambda: os.path.exists(self.path) and os.unlink(self.path))
        self.engine = create_async_engine(
            f"sqlite+aiosqlite:///{self.path}",
            connect_args={"timeout": 30},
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
        p = mock.patch.object(settings, "debug", True)
        p.start()
        self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)
        async with self.S() as s:
            await seed_economy(s)
            await s.commit()

    def _h(self, tg: int, ref: str | None = None) -> dict[str, str]:
        headers = {"X-Telegram-Init-Data": f"dev:{tg}"}
        if ref:
            headers["X-Referral-Code"] = ref
        return headers

    async def test_parallel_first_requests_new_user(self):
        paths = ("/api/v1/me", "/api/v1/miner", "/api/v1/daily/status")
        # Несколько новых игроков подряд: гонка первого входа должна стабильно ловиться.
        for i in range(8):
            tg = NEW_TG + i
            responses = await asyncio.gather(
                *[self.client.get(path, headers=self._h(tg)) for path in paths]
            )
            for path, r in zip(paths, responses):
                self.assertEqual(r.status_code, 200, f"{path} tg={tg}: {r.status_code} {r.text}")
            async with self.S() as s:
                users = (await s.scalars(select(User).where(User.telegram_id == tg))).all()
                self.assertEqual(len(users), 1)
                miners = (
                    await s.scalars(select(Miner).where(Miner.user_id == users[0].id))
                ).all()
                self.assertEqual(len(miners), 1)

    async def test_parallel_get_or_create_same_telegram_id(self):
        async def once():
            async with self.S() as s:
                user = await get_or_create_user(s, telegram_id=NEW_TG + 7, username="race")
                await s.commit()
                return user.id

        ids = await asyncio.gather(*[once() for _ in range(6)])
        self.assertEqual(len(set(ids)), 1)
        async with self.S() as s:
            n_users = await s.scalar(
                select(func.count()).select_from(User).where(User.telegram_id == NEW_TG + 7)
            )
            n_miners = await s.scalar(
                select(func.count()).select_from(Miner).where(Miner.user_id == ids[0])
            )
        self.assertEqual(n_users, 1)
        self.assertEqual(n_miners, 1)

    async def test_existing_user_is_not_bound_by_later_ref(self):
        inviter = await self.client.get("/api/v1/me", headers=self._h(INVITER_TG))
        self.assertEqual(inviter.status_code, 200, inviter.text)
        inviter_id = inviter.json()["id"]
        first = await self.client.get("/api/v1/me", headers=self._h(NEW_TG + 3))
        self.assertEqual(first.status_code, 200, first.text)
        again = await self.client.get(
            "/api/v1/me", headers=self._h(NEW_TG + 3, f"ref_{inviter_id}")
        )
        self.assertEqual(again.status_code, 200, again.text)
        async with self.S() as s:
            user = await s.scalar(select(User).where(User.telegram_id == NEW_TG + 3))
            assert user is not None
            self.assertIsNone(user.referred_by_id)

    async def test_missing_miner_is_recreated_on_login(self):
        created = await self.client.get("/api/v1/me", headers=self._h(NEW_TG + 4))
        self.assertEqual(created.status_code, 200, created.text)
        uid = created.json()["id"]
        async with self.S() as s:
            miner = await s.scalar(select(Miner).where(Miner.user_id == uid))
            assert miner is not None
            await s.delete(miner)
            await s.commit()
        me_resp = await self.client.get("/api/v1/me", headers=self._h(NEW_TG + 4))
        self.assertEqual(me_resp.status_code, 200, me_resp.text)
        self.assertIsNone(me_resp.json().get("miner"))
        miner_resp = await self.client.get("/api/v1/miner", headers=self._h(NEW_TG + 4))
        self.assertEqual(miner_resp.status_code, 200, miner_resp.text)
        async with self.S() as s:
            n = await s.scalar(select(func.count()).select_from(Miner).where(Miner.user_id == uid))
        self.assertEqual(n, 1)


class UnhandledErrorLogTest(unittest.IsolatedAsyncioTestCase):
    async def test_unhandled_logs_path_without_query(self):
        from app.api import miner as miner_api

        async def boom(*_a, **_k):
            raise RuntimeError("boom-for-log")

        cp.reset_state()
        self.addCleanup(cp.reset_state)
        fd, path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}", connect_args={"timeout": 30})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(engine.dispose)
        S = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

        async def _db():
            async with S() as s:
                yield s

        app.dependency_overrides[get_db] = _db
        self.addCleanup(app.dependency_overrides.clear)
        p = mock.patch.object(settings, "debug", True)
        p.start()
        self.addCleanup(p.stop)
        async with S() as s:
            await seed_economy(s)
            await s.commit()

        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            with mock.patch.object(miner_api.miner_svc, "get_miner_view", boom):
                with self.assertLogs("app.main", level="ERROR") as captured:
                    r = await client.get(
                        "/api/v1/miner?token=secret-should-not-appear",
                        headers={"X-Telegram-Init-Data": "dev:88001999"},
                    )
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.json(), {"detail": "Internal Server Error"})
        text = "\n".join(captured.output)
        self.assertIn("Unhandled GET /api/v1/miner", text)
        self.assertIn("boom-for-log", text)
        self.assertNotIn("secret-should-not-appear", text)
        self.assertNotIn("dev:88001999", text)


@unittest.skipUnless(PG_URL, "нет TEST_PG_URL — гонка первого входа на Postgres пропущена")
class UserCreateRacePostgresTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        cp.reset_state()
        self.addCleanup(cp.reset_state)
        self.engine = create_async_engine(PG_URL, pool_size=10, max_overflow=10)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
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
        async with self.S() as s:
            await seed_economy(s)
            await s.commit()

    async def test_parallel_first_requests_new_user(self):
        paths = ("/api/v1/me", "/api/v1/miner", "/api/v1/daily/status")
        for i in range(12):
            tg = NEW_TG + 50 + i
            headers = {"X-Telegram-Init-Data": f"dev:{tg}"}
            responses = await asyncio.gather(*[self.client.get(path, headers=headers) for path in paths])
            for path, r in zip(paths, responses):
                self.assertEqual(r.status_code, 200, f"{path} tg={tg}: {r.status_code} {r.text}")
            async with self.S() as s:
                n_users = await s.scalar(
                    select(func.count()).select_from(User).where(User.telegram_id == tg)
                )
                user = await s.scalar(select(User).where(User.telegram_id == tg))
                assert user is not None
                n_miners = await s.scalar(
                    select(func.count()).select_from(Miner).where(Miner.user_id == user.id)
                )
            self.assertEqual(n_users, 1)
            self.assertEqual(n_miners, 1)
