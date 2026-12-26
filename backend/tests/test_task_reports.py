"""Жалобы на задания: миграция 035, создание, антиспам, список, разбор, карточка в чат."""

from __future__ import annotations

import importlib.util
import itertools
import pathlib
import unittest
import warnings
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models import Task, TaskReport, User
from app.services import gameday
from app.services import support_topics
from app.services import task_reports as svc

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
_TG = itertools.count(81000)
BOT = "test-bot-token-reports"
CHAT = -1001999000111  # условный id закрытого чата, не настоящий


def _load_migration():
    path = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "035_task_reports.py"
    spec = importlib.util.spec_from_file_location("m035", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CardAndNormalizeTest(unittest.TestCase):
    def test_reasons_and_comment(self):
        self.assertEqual(svc.normalize_reason("SPAM"), "spam")
        for reason in svc.REASONS:
            self.assertEqual(svc.normalize_reason(reason), reason)
        with self.assertRaises(svc.ReportError) as cm:
            svc.normalize_reason("ticket")
        self.assertEqual(cm.exception.code, "bad_reason")
        self.assertIsNone(svc.normalize_comment("  ", reason="spam"))
        self.assertEqual(svc.normalize_comment("  текст  ", reason="spam"), "текст")
        with self.assertRaises(svc.ReportError) as cm:
            svc.normalize_comment("   ", reason="other")
        self.assertEqual(cm.exception.code, "comment_required")
        with self.assertRaises(svc.ReportError) as cm:
            svc.normalize_comment("x" * (svc.MAX_COMMENT + 1), reason="spam")
        self.assertEqual(cm.exception.code, "bad_comment")

    def test_card_title_is_not_ticket(self):
        kb = svc.report_keyboard(42)
        row = kb["inline_keyboard"][0]
        self.assertEqual(row[0], {"text": "Принято", "callback_data": "report:accept:42"})
        self.assertEqual(row[1], {"text": "Отклонить", "callback_data": "report:reject:42"})
        author = User(id=1, telegram_id=11, username="author", first_name="Автор")
        reporter = User(id=2, telegram_id=22, username="rep", first_name="Игрок")
        task = Task(id=5, creator_id=1, title="Сделать скрин", description="d", reward=Decimal("0.1"), total_slots=1)
        report = TaskReport(id=9, task_id=5, reporter_id=2, reason="scam", comment="кинули", status="open")
        card = svc.format_card(report, task, author, reporter)
        self.assertTrue(card.startswith("Жалоба #9"))
        self.assertFalse(card.startswith("Тикет #"))
        self.assertNotIn("Тикет #", card.split("\n", 1)[0])
        self.assertIn("Обман или мошенничество", card)
        self.assertIn("кинули", card)
        self.assertIn("@rep", card)
        self.assertIn("#5", card)


class MigrationTest(unittest.TestCase):
    def test_035_upgrade_downgrade(self):
        import sqlalchemy as sa
        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        mod = _load_migration()
        self.assertEqual((mod.revision, mod.down_revision), ("035", "034"))
        eng = sa.create_engine("sqlite://")
        with eng.begin() as conn:
            Base.metadata.create_all(conn, tables=[User.__table__, Task.__table__])

        def apply(fn):
            with eng.begin() as conn:
                with mock.patch.object(mod, "op", Operations(MigrationContext.configure(conn))):
                    fn()

        apply(mod.upgrade)
        apply(mod.upgrade)
        insp = sa.inspect(eng)
        cols = {c["name"] for c in insp.get_columns("task_reports")}
        self.assertTrue(
            {
                "id",
                "task_id",
                "reporter_id",
                "reason",
                "comment",
                "status",
                "resolution_note",
                "resolved_by_id",
                "resolved_at",
                "chat_id",
                "chat_message_id",
                "created_at",
            }
            <= cols
        )
        indexes = {i["name"] for i in insp.get_indexes("task_reports")}
        self.assertIn("ix_task_reports_task_id", indexes)
        self.assertIn("ix_task_reports_reporter_id", indexes)
        self.assertIn("ix_task_reports_status", indexes)
        apply(mod.downgrade)
        self.assertFalse(sa.inspect(eng).has_table("task_reports"))
        apply(mod.downgrade)


class FakeTg:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None

    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        if str(url).endswith("/createForumTopic"):
            return FakeTg.Topic(12)
        n = sum(
            1
            for c in FakeTg.calls
            if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
        )
        return FakeTg.Resp(1000 + n)

    class Topic:
        def __init__(self, tid):
            self.status_code = 200
            self._tid = tid

        def json(self):
            return {"ok": True, "result": {"message_thread_id": self._tid}}

    class Resp:
        def __init__(self, mid):
            self.status_code = 200
            self._mid = mid

        def json(self):
            return {"ok": True, "result": {"message_id": self._mid}}


class FailTg(FakeTg):
    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        r = FakeTg.Resp(0)
        r.status_code = 403
        return r


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.db.session import get_db
        from app.main import app

        FakeTg.calls = []
        support_topics.reset()
        self.addCleanup(support_topics.reset)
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
        self.patches = [
            mock.patch.object(settings, "debug", True),
            mock.patch.object(settings, "telegram_bot_token", BOT),
            mock.patch.object(settings, "support_chat_id", CHAT),
            mock.patch("app.services.tg_notify._async_client", FakeTg),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def user(self, **kw) -> int:
        tg = next(_TG)
        async with self.S() as s:
            s.add(User(telegram_id=tg, username=kw.pop("username", "player"), **kw))
            await s.commit()
        return tg

    async def user_row(self, tg: int) -> User:
        async with self.S() as s:
            return (await s.execute(select(User).where(User.telegram_id == tg))).scalar_one()

    async def make_task(self, creator_tg: int, title: str = "Чужое задание") -> int:
        async with self.S() as s:
            creator = (await s.execute(select(User).where(User.telegram_id == creator_tg))).scalar_one()
            task = Task(
                creator_id=creator.id,
                title=title,
                description="описание задания",
                reward=Decimal("0.1"),
                total_slots=3,
                status="active",
            )
            s.add(task)
            await s.commit()
            await s.refresh(task)
            return task.id

    @staticmethod
    def h(tg: int, **extra) -> dict:
        return {"X-Telegram-Init-Data": f"dev:{tg}", **extra}

    def bot_h(self, token: str | None = BOT) -> dict:
        return {"X-Bot-Token": token} if token is not None else {}

    async def post_report(self, tg, task_id, reason="spam", comment=None):
        body = {"reason": reason}
        if comment is not None:
            body["comment"] = comment
        return await self.client.post(f"/api/v1/tasks/{task_id}/reports", headers=self.h(tg), json=body)

    def _player_messages(self, reporter_tg: int) -> list:
        out = []
        for call in FakeTg.calls:
            payload = call.get("json") or {}
            if payload.get("chat_id") == reporter_tg:
                out.append(call)
        return out

    async def test_create_forwards_card_with_buttons(self):
        author = await self.user(username="author", first_name="Автор")
        reporter = await self.user(username="rep", first_name="Игрок")
        task_id = await self.make_task(author, "Купи подписку")
        r = await self.post_report(reporter, task_id, reason="scam", comment="просили пароль")
        self.assertEqual(r.status_code, 201, r.text)
        body = r.json()
        self.assertEqual((body["task_id"], body["reason"], body["status"]), (task_id, "scam", "open"))
        send_calls = [c for c in FakeTg.calls if str(c["url"]).endswith("/sendMessage")]
        self.assertEqual(len(send_calls), 1)
        payload = send_calls[0]["json"]
        self.assertEqual(payload["chat_id"], CHAT)
        self.assertTrue(payload["text"].startswith("Жалоба #"))
        self.assertFalse(payload["text"].startswith("Тикет #"))
        self.assertIn("Купи подписку", payload["text"])
        self.assertIn("Обман или мошенничество", payload["text"])
        self.assertIn("просили пароль", payload["text"])
        kb = payload["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(kb[0]["callback_data"], f"report:accept:{body['id']}")
        self.assertEqual(kb[1]["callback_data"], f"report:reject:{body['id']}")
        self.assertEqual(self._player_messages(reporter), [])
        async with self.S() as s:
            row = await s.get(TaskReport, body["id"])
            self.assertEqual(row.chat_id, CHAT)
            self.assertIsNotNone(row.chat_message_id)

    async def test_six_reasons_and_other_requires_comment(self):
        author = await self.user()
        for reason in svc.REASONS:
            reporter = await self.user()
            task_id = await self.make_task(author, f"Задание {reason}")
            comment = "нужно пояснение" if reason == "other" else None
            r = await self.post_report(reporter, task_id, reason=reason, comment=comment)
            self.assertEqual(r.status_code, 201, r.text)
        reporter = await self.user()
        task_id = await self.make_task(author, "Ещё одно")
        bad = await self.post_report(reporter, task_id, reason="other")
        self.assertEqual((bad.status_code, bad.json()["detail"]["code"]), (400, "comment_required"))
        unknown = await self.post_report(reporter, task_id, reason="ads")
        self.assertEqual((unknown.status_code, unknown.json()["detail"]["code"]), (400, "bad_reason"))
        long = await self.post_report(reporter, task_id, reason="spam", comment="x" * 501)
        self.assertEqual(long.status_code, 422)

    async def test_cannot_report_own_task_or_missing(self):
        author = await self.user()
        task_id = await self.make_task(author)
        own = await self.post_report(author, task_id, reason="spam")
        self.assertEqual((own.status_code, own.json()["detail"]["code"]), (400, "own_task"))
        missing = await self.post_report(author, 999999, reason="spam")
        self.assertEqual((missing.status_code, missing.json()["detail"]["code"]), (404, "task_not_found"))

    async def test_duplicate_and_antispam(self):
        author = await self.user()
        reporter = await self.user()
        task_a = await self.make_task(author, "A")
        first = await self.post_report(reporter, task_a, reason="spam")
        self.assertEqual(first.status_code, 201, first.text)
        dup = await self.post_report(reporter, task_a, reason="scam")
        self.assertEqual((dup.status_code, dup.json()["detail"]["code"]), (409, "duplicate"))

        task_b = await self.make_task(author, "B")
        soon = await self.post_report(reporter, task_b, reason="mismatch")
        self.assertEqual((soon.status_code, soon.json()["detail"]["code"]), (429, "too_soon"))

        async with self.S() as s:
            u = (await s.execute(select(User).where(User.telegram_id == reporter))).scalar_one()
            rows = (await s.execute(select(TaskReport).where(TaskReport.reporter_id == u.id))).scalars().all()
            for row in rows:
                row.created_at = svc.utcnow() - timedelta(minutes=2)
            day_start = gameday.day_start_of()
            stamp = svc.utcnow() - timedelta(minutes=2)
            if stamp < day_start:
                stamp = day_start
            for i in range(svc.DAILY_LIMIT - len(rows)):
                task = Task(
                    creator_id=(await s.execute(select(User).where(User.telegram_id == author))).scalar_one().id,
                    title=f"лимит {i}",
                    description="d",
                    reward=Decimal("0.1"),
                    total_slots=1,
                    status="active",
                )
                s.add(task)
                await s.flush()
                s.add(
                    TaskReport(
                        task_id=task.id,
                        reporter_id=u.id,
                        reason="spam",
                        status="open",
                        created_at=stamp,
                    )
                )
            await s.commit()
        task_c = await self.make_task(author, "C")
        daily = await self.post_report(reporter, task_c, reason="unsafe")
        self.assertEqual((daily.status_code, daily.json()["detail"]["code"]), (429, "daily_limit"))

    async def test_saves_without_chat_id_and_when_telegram_fails(self):
        author = await self.user()
        reporter = await self.user()
        task_id = await self.make_task(author)
        with mock.patch.object(settings, "support_chat_id", None):
            with self.assertLogs("app.services.task_reports", "WARNING") as cm:
                r = await self.post_report(reporter, task_id, reason="prohibited")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(any("SUPPORT_CHAT_ID" in line for line in cm.output))
        async with self.S() as s:
            row = await s.get(TaskReport, r.json()["id"])
            self.assertIsNone(row.chat_id)
            self.assertIsNone(row.chat_message_id)

        reporter2 = await self.user()
        task2 = await self.make_task(author, "второе")
        FakeTg.calls = []
        with mock.patch("app.services.tg_notify._async_client", FailTg):
            with self.assertLogs("app.services.task_reports", "WARNING") as cm:
                r2 = await self.post_report(reporter2, task2, reason="spam")
        self.assertEqual(r2.status_code, 201, r2.text)
        self.assertTrue(any("failed to forward" in line for line in cm.output))

    async def test_list_and_resolve_owner_admin_only(self):
        author = await self.user(username="author")
        reporter = await self.user(username="rep")
        owner = await self.user(username="owner", is_owner=True)
        admin = await self.user(username="admin", is_admin=True)
        ambassador = await self.user(username="amb", is_ambassador=True)
        player = await self.user(username="plain")
        task_id = await self.make_task(author, "Проверка прав")
        created = await self.post_report(reporter, task_id, reason="unsafe", comment="просят паспорт")
        self.assertEqual(created.status_code, 201, created.text)
        rid = created.json()["id"]

        for tg in (player, ambassador, reporter):
            denied = await self.client.get("/api/v1/admin/reports", headers=self.h(tg))
            self.assertEqual(denied.status_code, 403, denied.text)
            denied_r = await self.client.post(
                f"/api/v1/admin/reports/{rid}/resolve",
                headers=self.h(tg),
                json={"decision": "accepted"},
            )
            self.assertEqual(denied_r.status_code, 403, denied_r.text)

        listed = await self.client.get("/api/v1/admin/reports?status=open", headers=self.h(owner))
        self.assertEqual(listed.status_code, 200, listed.text)
        data = listed.json()
        self.assertEqual(data["open_count"], 1)
        self.assertEqual(data["items"][0]["id"], rid)
        self.assertEqual(data["items"][0]["task_title"], "Проверка прав")
        self.assertEqual(data["items"][0]["reason"], "unsafe")
        self.assertEqual(data["items"][0]["comment"], "просят паспорт")
        self.assertEqual(data["items"][0]["reporter"]["telegram_id"], reporter)
        self.assertEqual(data["items"][0]["author"]["telegram_id"], author)

        FakeTg.calls = []
        resolved = await self.client.post(
            f"/api/v1/admin/reports/{rid}/resolve",
            headers=self.h(admin),
            json={"decision": "accepted", "note": "проверили"},
        )
        self.assertEqual(resolved.status_code, 200, resolved.text)
        self.assertEqual(resolved.json()["status"], "accepted")
        self.assertEqual(self._player_messages(reporter), [])
        edit_calls = [c for c in FakeTg.calls if c["url"].endswith("/editMessageText")]
        self.assertTrue(edit_calls)
        self.assertIn("Итог: принята", edit_calls[0]["json"]["text"])
        self.assertEqual(edit_calls[0]["json"]["reply_markup"], {"inline_keyboard": []})

        again = await self.client.post(
            f"/api/v1/admin/reports/{rid}/resolve",
            headers=self.h(owner),
            json={"decision": "rejected"},
        )
        self.assertEqual((again.status_code, again.json()["detail"]["code"]), (409, "already_resolved"))

        listed_admin = await self.client.get("/api/v1/admin/reports?status=accepted", headers=self.h(admin))
        self.assertEqual(listed_admin.status_code, 200, listed_admin.text)
        self.assertEqual(listed_admin.json()["items"][0]["resolved_by"]["telegram_id"], admin)
        self.assertEqual(listed_admin.json()["open_count"], 0)

    async def test_internal_bot_resolve_and_auth(self):
        author = await self.user()
        reporter = await self.user()
        admin = await self.user(is_admin=True)
        player = await self.user()
        task_id = await self.make_task(author)
        created = await self.post_report(reporter, task_id, reason="mismatch")
        rid = created.json()["id"]

        self.assertEqual(
            (await self.client.post(f"/api/v1/support/internal/reports/{rid}/resolve", json={"decision": "rejected"})).status_code,
            401,
        )
        self.assertEqual(
            (
                await self.client.post(
                    f"/api/v1/support/internal/reports/{rid}/resolve",
                    headers=self.bot_h("wrong"),
                    json={"decision": "rejected", "resolved_by_tg_id": admin},
                )
            ).status_code,
            401,
        )

        forbidden = await self.client.post(
            f"/api/v1/support/internal/reports/{rid}/resolve",
            headers=self.bot_h(),
            json={"decision": "rejected", "resolved_by_tg_id": player},
        )
        self.assertEqual((forbidden.status_code, forbidden.json()["detail"]["code"]), (403, "forbidden"))

        FakeTg.calls = []
        ok = await self.client.post(
            f"/api/v1/support/internal/reports/{rid}/resolve",
            headers=self.bot_h(),
            json={"decision": "rejected", "resolved_by_tg_id": admin},
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["status"], "rejected")
        self.assertEqual(self._player_messages(reporter), [])
        missing = await self.client.post(
            "/api/v1/support/internal/reports/999999/resolve",
            headers=self.bot_h(),
            json={"decision": "accepted", "resolved_by_tg_id": admin},
        )
        self.assertEqual(missing.status_code, 404)

        # «Снять за нарушение» по-прежнему только у владельца
        admin_violation = await self.client.post(
            f"/api/v1/tasks/{task_id}/owner/violation",
            headers=self.h(admin),
            json={"reason": "тест"},
        )
        self.assertEqual(admin_violation.status_code, 403, admin_violation.text)
