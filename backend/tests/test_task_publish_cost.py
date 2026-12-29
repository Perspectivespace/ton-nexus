"""Сумма публикации черновика совпадает со списанием publish_task (выплаты + комиссия)."""

import asyncio
import unittest
import warnings
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models import Task, User  # noqa: F401
from app.services import tasks as t_svc

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal


async def _env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _user(s, tg, *, balance="0", ambassador=False, admin=False):
    u = User(telegram_id=tg, balance=D(balance), is_ambassador=ambassador, is_admin=admin)
    s.add(u)
    await s.flush()
    return u


class DraftPublishCostTests(unittest.TestCase):
    def test_cost_matches_publish_charge(self):
        async def run():
            engine, Session = await _env()
            async with Session() as s:
                admin = await _user(s, 1, admin=True)
                amb = await _user(s, 2, balance="10", ambassador=True)
                v = await t_svc.create_task(
                    s, creator=amb, title="T", description="D", reward=D("0.1"), total_slots=2,
                )
                self.assertIsNone(await t_svc.draft_publish_cost(s, v))
                await t_svc.approve_task(s, task_id=v.id, actor=admin)
                task = await s.get(Task, v.id)
                cost = await t_svc.draft_publish_cost(s, task)
                self.assertIsNotNone(cost)
                self.assertGreater(cost, D(task.reward) * task.total_slots)
                before = D(amb.balance)
                await t_svc.publish_task(s, task_id=v.id, actor=amb)
                await s.refresh(amb)
                await s.refresh(task)
                self.assertEqual(D(task.budget_locked), cost)
                self.assertEqual(before - D(amb.balance), cost)
                self.assertIsNone(await t_svc.draft_publish_cost(s, task))
            await engine.dispose()

        asyncio.run(run())

    def test_active_task_has_no_publish_cost(self):
        async def run():
            engine, Session = await _env()
            async with Session() as s:
                view = t_svc.TaskView(
                    id=1, title="t", description="d", task_type="visit", target_url=None,
                    reward=D("0.1"), total_slots=1, filled_slots=0, status="active",
                    min_level=1, xp_reward=0, creator_id=1, expires_at=None,
                )
                self.assertIsNone(await t_svc.draft_publish_cost(s, view))
            await engine.dispose()

        asyncio.run(run())
