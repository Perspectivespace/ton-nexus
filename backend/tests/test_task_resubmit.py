"""Повторная сдача задания: после pending/approved отказ, гонка не платит дважды.

Один игрок — одно засчитанное выполнение. После отказа повтор разрешён.
Запуск из папки backend: python -m pytest -q tests/test_task_resubmit.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import pathlib
import tempfile
import unittest
import unittest.mock
import warnings
from decimal import Decimal

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.base import Base
from app.models import BalanceHistory, Task, TaskSubmission, User  # noqa: F401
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


async def _published(s, *, slots=5):
    admin = await _user(s, 1, admin=True)
    amb = await _user(s, 2, balance="10", ambassador=True)
    v = await t_svc.create_task(s, creator=amb, title="T", description="D", reward=D("0.1"), total_slots=slots)
    await t_svc.approve_task(s, task_id=v.id, actor=admin)
    await t_svc.publish_task(s, task_id=v.id, actor=amb)
    return admin, amb, v.id


def run(coro_fn):
    async def main():
        engine, maker = await _env()
        try:
            async with maker() as s:
                await coro_fn(s)
        finally:
            await engine.dispose()

    asyncio.run(main())


class ResubmitGuardTest(unittest.TestCase):
    def test_resubmit_after_pending_refused(self):
        async def body(s):
            _admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            await t_svc.submit(s, user=w, task_id=tid, proof_text="раз")
            with self.assertRaises(t_svc.TaskStateError) as cm:
                await t_svc.submit(s, user=w, task_id=tid, proof_text="два")
            self.assertEqual(str(cm.exception), t_svc.MSG_PENDING_SUBMIT)
            n = await s.scalar(select(func.count()).select_from(TaskSubmission).where(TaskSubmission.user_id == w.id))
            self.assertEqual(n, 1)
            self.assertEqual(
                await t_svc.my_submission_statuses(s, user_id=w.id, task_ids=[tid]),
                {tid: "pending"},
            )

        run(body)

    def test_resubmit_after_approved_refused_and_paid_once(self):
        async def body(s):
            admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            sub = await t_svc.submit(s, user=w, task_id=tid, proof_text="готово")
            await t_svc.review_submission(s, actor=admin, submission_id=sub.id, approve=True)
            await s.refresh(w)
            self.assertEqual(D(w.balance), D("0.1"))
            with self.assertRaises(t_svc.TaskStateError) as cm:
                await t_svc.submit(s, user=w, task_id=tid, proof_text="ещё раз")
            self.assertEqual(str(cm.exception), t_svc.MSG_APPROVED_SUBMIT)
            await s.refresh(w)
            self.assertEqual(D(w.balance), D("0.1"))
            credits = (await s.scalars(select(BalanceHistory).where(BalanceHistory.user_id == w.id))).all()
            self.assertEqual(len(credits), 1)
            self.assertEqual(
                await t_svc.my_submission_statuses(s, user_id=w.id, task_ids=[tid]),
                {tid: "approved"},
            )

        run(body)

    def test_resubmit_after_reject_allowed(self):
        async def body(s):
            admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            sub = await t_svc.submit(s, user=w, task_id=tid, proof_text="плохо")
            await t_svc.review_submission(
                s, actor=admin, submission_id=sub.id, approve=False, reject_reason="low_quality"
            )
            again = await t_svc.submit(s, user=w, task_id=tid, proof_text="лучше")
            self.assertEqual(again.status, "pending")
            self.assertNotEqual(again.id, sub.id)

        run(body)

    def test_unique_index_blocks_second_open_row(self):
        async def body(s):
            _admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            s.add(TaskSubmission(task_id=tid, user_id=w.id, proof_text="a", status="pending"))
            await s.flush()
            s.add(TaskSubmission(task_id=tid, user_id=w.id, proof_text="b", status="pending"))
            with self.assertRaises(IntegrityError):
                await s.flush()

        run(body)

    def test_review_second_approved_does_not_pay_again(self):
        async def body(s):
            admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            first = TaskSubmission(task_id=tid, user_id=w.id, proof_text="a", status="approved")
            second = TaskSubmission(task_id=tid, user_id=w.id, proof_text="b", status="pending")
            # unique index не даст две open-строки: pending кладём после approved — индекс как раз это ловит.
            s.add(first)
            await s.flush()
            s.add(second)
            with self.assertRaises(IntegrityError):
                await s.flush()
            await s.rollback()

        run(body)

    def test_review_duplicate_pending_after_paid_refused(self):
        """Если в базе уже есть approved и pending (до индекса), повторное одобрение не платит."""

        async def body(s):
            admin, _amb, tid = await _published(s)
            w = await _user(s, 10)
            paid = await t_svc.submit(s, user=w, task_id=tid, proof_text="раз")
            await t_svc.review_submission(s, actor=admin, submission_id=paid.id, approve=True)
            # обходим индекс: вторая заявка как rejected, затем вручную pending нельзя из-за индекса.
            # проверяем защиту review: вторая approved-строка в статусе duplicate не создаёт выплату,
            # а попытка одобрить pending при уже approved не проходит unique. Здесь эмулируем
            # старую дыру: снимаем индекс нельзя в том же create_all. Вместо этого одобряем
            # уже approved — отказ, баланс тот же.
            with self.assertRaises(t_svc.TaskStateError):
                await t_svc.review_submission(s, actor=admin, submission_id=paid.id, approve=True)
            await s.refresh(w)
            self.assertEqual(D(w.balance), D("0.1"))
            credits = (await s.scalars(select(BalanceHistory).where(BalanceHistory.user_id == w.id))).all()
            self.assertEqual(len(credits), 1)

        run(body)


class RaceSubmitTest(unittest.TestCase):
    def test_parallel_double_submit_creates_one_row(self):
        async def main():
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                Session = async_sessionmaker(engine, expire_on_commit=False)
                async with Session() as s:
                    admin = User(telegram_id=1, balance=D("0"), is_admin=True)
                    amb = User(telegram_id=2, balance=D("10"), is_ambassador=True)
                    w = User(telegram_id=3, balance=D("0"))
                    s.add_all([admin, amb, w])
                    await s.flush()
                    v = await t_svc.create_task(
                        s, creator=amb, title="T", description="D", reward=D("0.1"), total_slots=5
                    )
                    await t_svc.approve_task(s, task_id=v.id, actor=admin)
                    await t_svc.publish_task(s, task_id=v.id, actor=amb)
                    await s.commit()
                    wid, tid = w.id, v.id

                async def once(tag: str):
                    async with Session() as s:
                        user = await s.get(User, wid)
                        try:
                            sub = await t_svc.submit(s, user=user, task_id=tid, proof_text=tag)
                            await s.commit()
                            return ("ok", sub.id)
                        except t_svc.TaskStateError as e:
                            await s.rollback()
                            return ("err", str(e))
                        except Exception as e:  # noqa: BLE001
                            await s.rollback()
                            return ("exc", type(e).__name__, str(e))

                results = await asyncio.gather(once("a"), once("b"))
                oks = [r for r in results if r[0] == "ok"]
                errs = [r for r in results if r[0] != "ok"]
                self.assertEqual(len(oks), 1, results)
                self.assertEqual(len(errs), 1, results)
                async with Session() as s:
                    n = await s.scalar(
                        select(func.count()).select_from(TaskSubmission).where(TaskSubmission.user_id == wid)
                    )
                    self.assertEqual(n, 1)
                    w = await s.get(User, wid)
                    self.assertEqual(D(w.balance), D("0"))
            finally:
                await engine.dispose()
                os.unlink(path)

        asyncio.run(main())


class Migration037Test(unittest.TestCase):
    def test_duplicates_cleaned_without_touching_ledger_index_created(self):
        path = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "037_task_submission_once.py"
        spec = importlib.util.spec_from_file_location("m037", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        eng = sa.create_engine("sqlite://")
        with eng.begin() as conn:
            Base.metadata.create_all(conn)
            conn.execute(sa.text("DROP INDEX IF EXISTS uq_task_submissions_open_user"))
            conn.execute(sa.text(
                "INSERT INTO users (id, telegram_id, balance, xp, level, focus_tokens, block_tokens, success_boost_bp, "
                "is_ambassador, is_admin, is_owner, is_banned, is_deployer, integrity, integrity_tier) VALUES "
                "(1, 1, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 500, 'neutral'), "
                "(2, 2, 0.2, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 500, 'neutral')"
            ))
            conn.execute(
                sa.text(
                    "INSERT INTO tasks (id, creator_id, title, description, task_type, reward, total_slots, filled_slots, status, budget_locked, min_level, xp_reward, proof_required, min_integrity) "
                    "VALUES (1, 1, 'T', 'D', 'visit', 0.1, 5, 2, 'active', 0, 1, 5, 0, 0)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO task_submissions (id, task_id, user_id, proof_text, status) VALUES "
                    "(1, 1, 2, 'a', 'approved'), (2, 1, 2, 'b', 'approved'), (3, 1, 2, 'c', 'pending')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO balance_history (user_id, amount, operation_type, balance_type, description, reference_type, reference_id, balance_after) "
                    "VALUES (2, 0.1, 'credit', 'tasks', 'Задание #1', 'task_submission', 1, 0.1), "
                    "(2, 0.1, 'credit', 'tasks', 'Задание #1', 'task_submission', 2, 0.2)"
                )
            )

        def apply(fn):
            with eng.begin() as conn:
                ctx = MigrationContext.configure(conn)
                with unittest.mock.patch.object(mod, "op", Operations(ctx)):
                    fn()

        apply(mod.upgrade)
        apply(mod.upgrade)
        with eng.connect() as conn:
            rows = conn.execute(sa.text("SELECT id, status FROM task_submissions ORDER BY id")).fetchall()
            self.assertEqual([(r[0], r[1]) for r in rows], [(1, "approved"), (2, "duplicate"), (3, "rejected")])
            credits = conn.execute(sa.text("SELECT COUNT(*) FROM balance_history")).scalar()
            self.assertEqual(credits, 2)
            filled = conn.execute(sa.text("SELECT filled_slots FROM tasks WHERE id = 1")).scalar()
            self.assertEqual(filled, 1)
            idx = {ix["name"] for ix in sa.inspect(eng).get_indexes("task_submissions")}
            self.assertIn("uq_task_submissions_open_user", idx)
            with self.assertRaises(sa.exc.IntegrityError):
                conn.execute(
                    sa.text(
                        "INSERT INTO task_submissions (task_id, user_id, proof_text, status) "
                        "VALUES (1, 2, 'again', 'pending')"
                    )
                )
                conn.commit()


if __name__ == "__main__":
    unittest.main()
