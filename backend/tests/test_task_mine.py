"""Список заданий текущего пользователя как автора: все статусы, черновики сверху."""

from __future__ import annotations

import asyncio
import itertools
import unittest
import warnings
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import Task, User  # noqa: F401
from app.services import tasks as t_svc

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
D = Decimal
_TG = itertools.count(8001)


async def _env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _user(s, *, ambassador=False, admin=False):
    u = User(telegram_id=next(_TG), balance=D("10"), is_ambassador=ambassador, is_admin=admin)
    s.add(u)
    await s.flush()
    return u


async def _task(s, creator, title, status):
    t = Task(
        creator_id=creator.id,
        title=title,
        description="описание",
        reward=D("0.1"),
        total_slots=2,
        status=status,
    )
    s.add(t)
    await s.flush()
    return t


class ListMineTests(unittest.TestCase):
    def test_returns_all_own_statuses_drafts_first(self):
        async def run():
            engine, Session = await _env()
            async with Session() as s:
                author = await _user(s, ambassador=True)
                other = await _user(s, ambassador=True)
                await _task(s, author, "Активное", "active")
                await _task(s, author, "На одобрении", "pending_approval")
                draft = await _task(s, author, "Черновик", "draft")
                await _task(s, author, "Отклонено", "rejected")
                await _task(s, author, "Завершено", "completed")
                await _task(s, author, "Пауза", "paused")
                await _task(s, author, "Закрыто", "closed")
                await _task(s, author, "Отменено", "cancelled")
                await _task(s, other, "Чужое", "draft")
                items = await t_svc.list_mine(s, creator_id=author.id)
                titles = [t.title for t in items]
                self.assertEqual(len(items), 8)
                self.assertEqual(titles[0], "Черновик")
                self.assertEqual(items[0].id, draft.id)
                self.assertEqual(set(titles), {
                    "Черновик", "Активное", "На одобрении", "Отклонено",
                    "Завершено", "Пауза", "Закрыто", "Отменено",
                })
                self.assertTrue(all(t.creator_id == author.id for t in items))
            await engine.dispose()

        asyncio.run(run())

    def test_pagination_limit_and_offset(self):
        async def run():
            engine, Session = await _env()
            async with Session() as s:
                author = await _user(s)
                for i in range(5):
                    await _task(s, author, f"T{i}", "active")
                page1 = await t_svc.list_mine(s, creator_id=author.id, limit=2, offset=0)
                page2 = await t_svc.list_mine(s, creator_id=author.id, limit=2, offset=2)
                page3 = await t_svc.list_mine(s, creator_id=author.id, limit=2, offset=4)
                self.assertEqual(len(page1), 2)
                self.assertEqual(len(page2), 2)
                self.assertEqual(len(page3), 1)
                ids = [t.id for t in page1 + page2 + page3]
                self.assertEqual(len(ids), len(set(ids)))
                empty = await t_svc.list_mine(s, creator_id=author.id, limit=2, offset=10)
                self.assertEqual(empty, [])
            await engine.dispose()

        asyncio.run(run())

    def test_empty_when_author_has_no_tasks(self):
        async def run():
            engine, Session = await _env()
            async with Session() as s:
                author = await _user(s)
                self.assertEqual(await t_svc.list_mine(s, creator_id=author.id), [])
            await engine.dispose()

        asyncio.run(run())


class MineApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.core.config import settings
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
        self._debug = mock.patch.object(settings, "debug", True)
        self._debug.start()
        self.addCleanup(self._debug.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def _user(self, **kw) -> tuple[int, int]:
        tg = next(_TG)
        async with self.S() as s:
            u = User(telegram_id=tg, username="author", **kw)
            s.add(u)
            await s.commit()
            await s.refresh(u)
            return tg, u.id

    @staticmethod
    def h(tg: int) -> dict:
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    async def test_mine_is_not_captured_as_task_id(self):
        tg, uid = await self._user(is_ambassador=True)
        async with self.S() as s:
            author = await s.get(User, uid)
            await _task(s, author, "Мой черновик", "draft")
            await s.commit()
        r = await self.client.get("/api/v1/tasks/mine", headers=self.h(tg))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "Мой черновик")
        self.assertEqual(data[0]["status"], "draft")
        self.assertEqual(data[0]["creator_id"], uid)

    async def test_mine_hides_other_authors(self):
        tg_a, uid_a = await self._user(is_admin=True)
        tg_b, uid_b = await self._user(is_ambassador=True)
        async with self.S() as s:
            a = await s.get(User, uid_a)
            b = await s.get(User, uid_b)
            await _task(s, a, "Админ черновик", "draft")
            await _task(s, b, "Чужой черновик", "draft")
            await s.commit()
        mine = (await self.client.get("/api/v1/tasks/mine", headers=self.h(tg_a))).json()
        self.assertEqual([x["title"] for x in mine], ["Админ черновик"])
        other = (await self.client.get("/api/v1/tasks/mine", headers=self.h(tg_b))).json()
        self.assertEqual([x["title"] for x in other], ["Чужой черновик"])

    async def test_mine_requires_auth(self):
        from app.core.config import settings

        with mock.patch.object(settings, "debug", False):
            r = await self.client.get("/api/v1/tasks/mine")
        self.assertEqual(r.status_code, 401)
