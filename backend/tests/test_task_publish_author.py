"""Публикация черновика: только автор. Админ и владелец на чужом черновике получают 403,
баланс автора не меняется. Возобновление с паузы админом этим правилом не закрывается.
"""

from __future__ import annotations

import itertools
import unittest
import warnings
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.messages import EN
from app.db.base import Base
from app.models import Task, User
from app.services.tasks import MSG_DRAFT_AUTHOR_ONLY

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
_TG = itertools.count(91000)


class PublishDraftAuthorTest(unittest.IsolatedAsyncioTestCase):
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

    async def user(self, *, balance="10", **kw) -> tuple[int, int]:
        tg = next(_TG)
        async with self.S() as s:
            u = User(telegram_id=tg, balance=D(balance), **kw)
            s.add(u)
            await s.commit()
            return tg, u.id

    async def draft(self, creator_id: int, *, reward="0.1", slots=2) -> int:
        async with self.S() as s:
            task = Task(
                creator_id=creator_id,
                title="Черновик автора",
                description="описание черновика",
                task_type="visit",
                target_url="https://example.com",
                reward=D(reward),
                total_slots=slots,
                filled_slots=0,
                status="draft",
                budget_locked=D("0"),
                commission_bp=1000,
            )
            s.add(task)
            await s.commit()
            await s.refresh(task)
            return task.id

    async def balance_of(self, user_id: int) -> Decimal:
        async with self.S() as s:
            u = await s.get(User, user_id)
            return D(u.balance)

    async def task_status(self, task_id: int) -> str:
        async with self.S() as s:
            t = await s.get(Task, task_id)
            return t.status

    @staticmethod
    def h(tg: int, lang: str | None = None) -> dict:
        headers = {"X-Telegram-Init-Data": f"dev:{tg}"}
        if lang:
            headers["X-Lang"] = lang
        return headers

    async def publish(self, tg: int, task_id: int, lang: str | None = None):
        return await self.client.post(f"/api/v1/tasks/{task_id}/publish", headers=self.h(tg, lang))

    async def test_author_publishes_successfully(self):
        author_tg, author_id = await self.user(balance="10", is_ambassador=True)
        task_id = await self.draft(author_id)
        before = await self.balance_of(author_id)
        r = await self.publish(author_tg, task_id)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "active")
        after = await self.balance_of(author_id)
        self.assertLess(after, before)
        self.assertEqual(await self.task_status(task_id), "active")

    async def test_admin_non_author_gets_403_and_balance_unchanged(self):
        author_tg, author_id = await self.user(balance="10", is_ambassador=True)
        admin_tg, _ = await self.user(balance="50", is_admin=True)
        task_id = await self.draft(author_id)
        before = await self.balance_of(author_id)
        r = await self.publish(admin_tg, task_id, lang="ru")
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(r.json()["detail"], MSG_DRAFT_AUTHOR_ONLY)
        self.assertEqual(await self.balance_of(author_id), before)
        self.assertEqual(await self.task_status(task_id), "draft")
        # автор по-прежнему может опубликовать свой черновик
        ok = await self.publish(author_tg, task_id)
        self.assertEqual(ok.status_code, 200, ok.text)

    async def test_owner_non_author_gets_403_and_english_detail(self):
        _, author_id = await self.user(balance="10", is_ambassador=True)
        owner_tg, _ = await self.user(balance="50", is_owner=True)
        task_id = await self.draft(author_id)
        before = await self.balance_of(author_id)
        r = await self.publish(owner_tg, task_id, lang="en")
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(r.json()["detail"], EN[MSG_DRAFT_AUTHOR_ONLY])
        self.assertEqual(await self.balance_of(author_id), before)
        self.assertEqual(await self.task_status(task_id), "draft")

    async def test_admin_can_resume_someone_elses_paused_task(self):
        author_tg, author_id = await self.user(balance="10", is_ambassador=True)
        admin_tg, _ = await self.user(is_admin=True)
        task_id = await self.draft(author_id)
        pub = await self.publish(author_tg, task_id)
        self.assertEqual(pub.status_code, 200, pub.text)
        pause = await self.client.post(f"/api/v1/tasks/{task_id}/pause", headers=self.h(admin_tg))
        self.assertEqual(pause.status_code, 200, pause.text)
        before = await self.balance_of(author_id)
        resume = await self.publish(admin_tg, task_id)
        self.assertEqual(resume.status_code, 200, resume.text)
        self.assertEqual(resume.json()["status"], "active")
        self.assertEqual(await self.balance_of(author_id), before)
