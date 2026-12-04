"""Снятие задания за нарушение: только владелец, деньги платформе, «Честность», запрет создавать."""

from __future__ import annotations

import asyncio
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import tasks as tasks_api
from app.core.messages import localize
from app.db.base import Base
from app.models import BalanceHistory, IntegrityEvent, Task, TaskOwnerAction, User  # noqa: F401
from app.services import gameday
from app.services import integrity as isvc
from app.services import integrity_rules as rules
from app.services import task_owner as ow
from app.services import tasks as t_svc
from app.services.economy_admin import set_setting
from app.services.economy_seed import seed_economy

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
D = Decimal
UTC = timezone.utc


async def _env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


_tg = [8000]


async def _user(s, *, balance="10", **flags):
    _tg[0] += 1
    u = User(telegram_id=_tg[0], balance=D(balance), **flags)
    s.add(u)
    await s.flush()
    return u


def _run(fn):
    async def wrap():
        engine, Session = await _env()
        try:
            async with Session() as s:
                await seed_economy(s)
                await set_setting(s, key="task_platform_commission_bp", value={"bp": 1000})
                await fn(s)
        finally:
            await engine.dispose()

    asyncio.run(wrap())


async def _task(s, creator):
    """Опубликованное задание: 0.1 × 10 + комиссия 10% = 1.1 TON."""
    view = await t_svc.create_task(
        s, creator=creator, title="Сделать и прислать скрин", description="Скриншот результата",
        reward=D("0.1"), total_slots=10, task_type="manual_proof", publish=True,
    )
    return await s.get(Task, view.id)


async def _draft(s, creator):
    view = await t_svc.create_task(
        s, creator=creator, title="Черновик задания", description="Пока без публикации",
        reward=D("0.1"), total_slots=3, task_type="manual_proof",
    )
    return await s.get(Task, view.id)


async def _mark(s, owner, task, reason=None):
    return await ow.remove_for_violation(s, task_id=task.id, actor=owner, reason=reason)


async def _shift(s, author_id, days_ago):
    rows = (
        await s.execute(
            select(TaskOwnerAction)
            .join(Task, Task.id == TaskOwnerAction.task_id)
            .where(
                Task.creator_id == author_id,
                TaskOwnerAction.action == ow.VIOLATION_ACTION,
                TaskOwnerAction.mode.is_(None),
            )
            .order_by(TaskOwnerAction.id.asc())
        )
    ).scalars().all()
    now = datetime.now(UTC)
    for row, days in zip(rows, days_ago, strict=True):
        row.created_at = now - timedelta(days=days)
    await s.flush()
    return rows


def _until_label(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    end = moment + timedelta(days=ow.VIOLATION_BLOCK_DAYS)
    return end.astimezone(gameday.MSK).strftime("%d.%m.%Y, %H:%M")


class Money(unittest.TestCase):
    def test_remainder_stays_with_platform_and_event_is_applied(self):
        async def body(s):
            owner = await _user(s, is_owner=True)
            author = await _user(s, balance="10", is_admin=True)
            task = await _task(s, author)
            await s.refresh(author)
            self.assertEqual(D(author.balance), D("8.9"))  # 1.0 выплат + 0.1 комиссии
            pend = []
            for i in range(5):
                w = await _user(s, balance="0")
                sub = await t_svc.submit(s, user=w, task_id=task.id, proof_text="готово")
                if i < 3:
                    await t_svc.review_submission(s, actor=author, submission_id=sub.id, approve=True)
                else:
                    pend.append(sub)
            await s.refresh(author)
            balance = D(author.balance)
            charged = await ow.ledger_net_charged_nano(s, task)
            await s.refresh(task)
            commission = task.creator_commission_nano

            # день уже в минусе: без исключения событие ушло бы на проверку (−75 + −40 ≤ −80)
            for i in range(5):
                ev = await isvc.record_event(
                    s, user_id=author.id, event_type="submission_rejected_duplicate",
                    source_type="submission", source_id=1000 + i,
                )
                self.assertEqual(ev.status, "applied")

            r = await _mark(s, owner, task, reason="накрутка")
            self.assertEqual(r.task.status, "cancelled")
            self.assertEqual(r.creator_delta_nano, 0)
            self.assertEqual(r.platform_delta_nano, -500_000_000)  # 5 свободных × 0.1, без комиссии
            await s.refresh(author)
            await s.refresh(task)
            self.assertEqual(D(author.balance), balance)
            self.assertEqual(await ow.ledger_net_charged_nano(s, task), charged)
            self.assertEqual(task.creator_commission_nano, commission)  # комиссия не дублируется
            self.assertEqual(task.creator_payout_nano, 500_000_000)  # 3 выплаты + 2 резерва
            refunds = await s.scalar(
                select(func.count(BalanceHistory.id)).where(BalanceHistory.balance_type == "task_refund")
            )
            self.assertEqual(refunds, 0)

            ev = await s.scalar(
                select(IntegrityEvent).where(
                    IntegrityEvent.user_id == author.id,
                    IntegrityEvent.event_type == ow.VIOLATION_EVENT,
                )
            )
            weight = rules.DEFAULT["weights"][ow.VIOLATION_EVENT]
            self.assertEqual(ev.status, "applied")
            self.assertEqual((ev.delta, ev.half_life_days), (weight["delta"], weight["half_life_days"]))
            self.assertEqual((weight["delta"], weight["half_life_days"]), (-40, 180))
            self.assertEqual(ev.reason, "накрутка")
            self.assertEqual(ev.source_id, task.id)

            log = await s.scalar(
                select(TaskOwnerAction).where(TaskOwnerAction.action == ow.VIOLATION_ACTION, TaskOwnerAction.mode.is_(None))
            )
            self.assertEqual(log.actor_id, owner.id)
            self.assertEqual(log.platform_delta_nano, -500_000_000)
            self.assertEqual(log.creator_delta_nano, 0)
            self.assertIn("накрутка", log.details)

            again = await _mark(s, owner, task, reason="ещё раз")
            self.assertTrue(again.already)
            n_events = await s.scalar(
                select(func.count(IntegrityEvent.id)).where(IntegrityEvent.event_type == ow.VIOLATION_EVENT)
            )
            self.assertEqual(n_events, 1)
            await s.refresh(author)
            self.assertEqual(D(author.balance), balance)

            await t_svc.review_submission(
                s, actor=author, submission_id=pend[0].id, approve=False, reject_reason="low_quality",
            )
            await s.refresh(author)
            await s.refresh(task)
            self.assertEqual(D(author.balance), balance)
            self.assertEqual(task.creator_payout_nano, 400_000_000)
            release = await s.scalar(select(TaskOwnerAction).where(TaskOwnerAction.mode == "release"))
            self.assertEqual(release.platform_delta_nano, -100_000_000)
            self.assertEqual(
                await s.scalar(select(func.count(BalanceHistory.id)).where(BalanceHistory.balance_type == "task_refund")),
                0,
            )

            worker = await s.get(User, pend[1].user_id)
            await t_svc.review_submission(s, actor=author, submission_id=pend[1].id, approve=True)
            await s.refresh(worker)
            await s.refresh(author)
            self.assertEqual(D(worker.balance), D("0.1"))
            self.assertEqual(D(author.balance), balance)

        _run(body)

    def test_blank_reason_partner_and_already_cancelled(self):
        async def body(s):
            owner = await _user(s, is_owner=True, balance="0")
            author = await _user(s, balance="10", is_admin=True)
            task = await _task(s, author)
            r = await _mark(s, owner, task, reason="   ")
            self.assertIsNone(
                (await s.scalar(select(IntegrityEvent.reason).where(IntegrityEvent.event_type == ow.VIOLATION_EVENT)))
            )
            self.assertNotIn("reason", r.note or "")
            with self.assertRaises(t_svc.TaskError):
                await ow.remove_for_violation(s, task_id=task.id, actor=owner, reason="я" * 501)

            other = await _task(s, author)
            await ow.cancel_task(s, task_id=other.id, actor=owner)
            before = await s.scalar(select(func.count(IntegrityEvent.id)))
            bal = D((await s.get(User, author.id)).balance)
            again = await _mark(s, owner, other, reason="поздно")
            self.assertTrue(again.already)
            self.assertEqual(await s.scalar(select(func.count(IntegrityEvent.id))), before)
            self.assertEqual(D((await s.get(User, author.id)).balance), bal)

            buyer = await _user(s)
            partner = await t_svc.create_task(
                s, creator=owner, title="Купи стикеры", description="набор стикеров",
                reward=D("1"), total_slots=5, task_type="partner",
                partner_telegram_id=buyer.telegram_id, publish=True,
            )
            r = await _mark(s, owner, partner, reason="чужая услуга")
            self.assertEqual((r.task.status, r.creator_delta_nano, r.platform_delta_nano), ("closed", 0, 0))
            ev = await s.scalar(
                select(IntegrityEvent).where(IntegrityEvent.source_id == partner.id, IntegrityEvent.event_type == ow.VIOLATION_EVENT)
            )
            self.assertEqual((ev.user_id, ev.status), (owner.id, "applied"))

            out = await tasks_api.owner_violation(
                task.id, tasks_api.ViolationBody(reason="повтор"), user=owner, db=s,
            )
            self.assertTrue(out.already)

        _run(body)


class Block(unittest.TestCase):
    def test_third_in_window_blocks_two_and_old_ones_do_not(self):
        async def body(s):
            self.assertEqual(
                (ow.VIOLATION_WINDOW_DAYS, ow.VIOLATION_STRIKES, ow.VIOLATION_BLOCK_DAYS),
                (90, 3, 30),
            )
            owner = await _user(s, is_owner=True)
            author = await _user(s, is_admin=True, balance="10")
            live = await _task(s, author)
            live_id = live.id

            async def drafts(n):
                made = []
                for _ in range(n):
                    d = await _draft(s, author)
                    await _mark(s, owner, d)
                    made.append(d.id)
                return made

            await drafts(2)
            ok = await _draft(s, author)
            self.assertEqual(ok.status, "draft")
            await _mark(s, owner, ok)

            fresh = (
                await s.execute(
                    select(TaskOwnerAction.created_at)
                    .join(Task, Task.id == TaskOwnerAction.task_id)
                    .where(Task.creator_id == author.id, TaskOwnerAction.mode.is_(None))
                    .order_by(TaskOwnerAction.id.desc())
                    .limit(1)
                )
            ).scalar_one()
            with self.assertRaises(t_svc.TaskPermissionError) as cm:
                await _draft(s, author)
            text = str(cm.exception)
            self.assertIn(_until_label(fresh), text)
            self.assertIn("три задания сняты за нарушение", text)
            en = localize(text, "en")
            self.assertIn(_until_label(fresh), en)
            self.assertIn("three of your tasks were removed", en)
            self.assertNotIn("МСК", en)

            still = await s.get(Task, live_id)
            self.assertEqual(still.status, "active")
            worker = await _user(s, balance="0")
            sub = await t_svc.submit(s, user=worker, task_id=live_id, proof_text="готово")
            self.assertEqual(sub.status, "pending")

            # три снятия далеко друг от друга — порог в окне 90 дней не набран
            await _shift(s, author.id, [200, 100, 0])
            outside = await _draft(s, author)
            self.assertEqual(outside.status, "draft")

            # три внутри 90 дней, но 30 дней блокировки уже прошли
            await _mark(s, owner, outside)
            # сейчас в журнале 4 снятия; оставим три старых внутри окна и одно ещё старше
            await _shift(s, author.id, [120, 40, 39, 38])
            expired = await _draft(s, author)
            self.assertEqual(expired.status, "draft")
            self.assertEqual((await s.get(Task, live_id)).status, "active")

        _run(body)

    def test_new_strike_extends_the_block(self):
        async def body(s):
            owner = await _user(s, is_owner=True)
            author = await _user(s, is_admin=True)
            for _ in range(3):
                await _mark(s, owner, await _draft(s, author))
            # 30 дней с третьего уже прошли, но сами снятия ещё внутри 90 — создать можно
            await _shift(s, author.id, [40, 39, 38])
            fourth = await _draft(s, author)
            self.assertEqual(fourth.status, "draft")
            await _mark(s, owner, fourth)
            fresh = (
                await s.execute(
                    select(TaskOwnerAction.created_at)
                    .where(TaskOwnerAction.task_id == fourth.id, TaskOwnerAction.mode.is_(None))
                )
            ).scalar_one()
            with self.assertRaises(t_svc.TaskPermissionError) as cm:
                await _draft(s, author)
            self.assertIn(_until_label(fresh), str(cm.exception))

        _run(body)


if __name__ == "__main__":
    unittest.main()
