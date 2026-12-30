"""Очередь сдач: проверяющий видит username и имя, без telegram_id."""

from __future__ import annotations

import asyncio
import unittest
import warnings
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import tasks as tasks_api
from app.db.base import Base
from app.models import Task, TaskSubmission, User  # noqa: F401
from app.services import tasks as t_svc
from app.services.economy_admin import set_setting
from app.services.economy_seed import seed_economy

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
D = Decimal

_tg = [19000]


async def _user(s, *, balance="10", **flags):
    _tg[0] += 1
    u = User(telegram_id=_tg[0], balance=D(balance), **flags)
    s.add(u)
    await s.flush()
    return u


class Base_(unittest.TestCase):
    def run_db(self, fn):
        async def wrap():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            Session = async_sessionmaker(engine, expire_on_commit=False)
            try:
                async with Session() as s:
                    await seed_economy(s)
                    await set_setting(s, key="task_platform_commission_bp", value={"bp": 1000})
                    await fn(s)
            finally:
                await engine.dispose()

        asyncio.run(wrap())


async def _visit(s, creator):
    v = await t_svc.create_task(
        s, creator=creator, title="Переход", description="Открой сайт",
        reward=None, total_slots=10, task_type="visit",
        target_url="https://example.com", publish=True, proof_required=False,
    )
    return await s.get(Task, v.id)


def _dump(row):
    return row.model_dump() if hasattr(row, "model_dump") else row.dict()


class InboxIdentity(Base_):
    def test_pending_has_username_and_name_without_telegram_id(self):
        async def body(s):
            owner = await _user(s, is_owner=True)
            author = await _user(s, username="authorfox", first_name="Автор")
            worker = await _user(s, balance="0", username="neonfox", first_name="Маша")
            nameless = await _user(s, balance="0", username=None, first_name="Петя")
            task = await _visit(s, author)
            task.status = "active"  # автор без роли админа: после одобрения публикации
            await s.flush()
            await t_svc.submit(s, user=worker, task_id=task.id, proof_text="готово")
            await t_svc.submit(s, user=nameless, task_id=task.id, proof_text="тоже")
            await s.commit()

            out = await tasks_api.pending_submissions(user=owner, db=s)
            self.assertEqual(len(out), 2)
            by_user = {row.user_id: _dump(row) for row in out}

            named = by_user[worker.id]
            self.assertEqual(named["username"], "neonfox")
            self.assertEqual(named["first_name"], "Маша")
            self.assertNotIn("telegram_id", named)
            self.assertNotEqual(named.get("username"), worker.telegram_id)

            only_name = by_user[nameless.id]
            self.assertIsNone(only_name["username"])
            self.assertEqual(only_name["first_name"], "Петя")
            self.assertNotIn("telegram_id", only_name)

            # автор задания тоже видит очередь своих сдач и те же публичные поля
            author_out = await tasks_api.pending_submissions(user=author, db=s)
            self.assertEqual({row.user_id for row in author_out}, {worker.id, nameless.id})
            for row in author_out:
                dumped = _dump(row)
                self.assertNotIn("telegram_id", dumped)
                self.assertIn("username", dumped)
                self.assertIn("first_name", dumped)

        self.run_db(body)

    def test_review_response_keeps_identity_without_telegram_id(self):
        async def body(s):
            owner = await _user(s, is_owner=True)
            worker = await _user(s, balance="0", username="neonfox", first_name="Маша")
            task = await _visit(s, owner)
            sub = await t_svc.submit(s, user=worker, task_id=task.id, proof_text="готово")
            await s.commit()

            reviewed = await tasks_api.review_submission(
                sub.id,
                tasks_api.ReviewBody(approve=True, note=None),
                user=owner,
                db=s,
            )
            dumped = _dump(reviewed)
            self.assertEqual(dumped["username"], "neonfox")
            self.assertEqual(dumped["first_name"], "Маша")
            self.assertNotIn("telegram_id", dumped)

        self.run_db(body)

    def test_submit_does_not_attach_reviewer_identity(self):
        async def body(s):
            owner = await _user(s, is_owner=True)
            worker = await _user(s, balance="0", username="neonfox", first_name="Маша")
            task = await _visit(s, owner)
            await s.commit()
            out = await tasks_api.submit_task(
                task.id,
                tasks_api.SubmitBody(proof_text="готово"),
                user=worker,
                db=s,
            )
            dumped = _dump(out)
            self.assertIsNone(dumped.get("username"))
            self.assertIsNone(dumped.get("first_name"))
            self.assertNotIn("telegram_id", dumped)

        self.run_db(body)
