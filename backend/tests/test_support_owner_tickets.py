"""Тикеты в приложении: список, ответ и закрытие только для владельца, синхронизация с чатом."""

from __future__ import annotations

import itertools
import unittest
import warnings
from datetime import timedelta
from unittest import mock

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models import SupportTicket, User
from app.services import support_tickets as svc
from app.services import support_topics

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
_TG = itertools.count(81000)
BOT = "test-bot-token-owner-tickets"
CHAT = -1001999000222  # условный id закрытого чата, не настоящий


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
            return FakeTg.Topic(11)
        n = sum(
            1
            for c in FakeTg.calls
            if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
        )
        return FakeTg.Resp(2000 + n)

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


class FailEditTg(FakeTg):
    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        if str(url).endswith("/editMessageReplyMarkup") or str(url).endswith("/sendMessage"):
            r = FakeTg.Resp(0)
            r.status_code = 403
            return r
        if str(url).endswith("/createForumTopic"):
            return FakeTg.Topic(11)
        n = sum(
            1
            for c in FakeTg.calls
            if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
        )
        return FakeTg.Resp(2000 + n)


def _calls(suffix: str) -> list[dict]:
    return [c for c in FakeTg.calls if str(c["url"]).endswith(suffix)]


class OwnerTicketsApiTest(unittest.IsolatedAsyncioTestCase):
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

    @staticmethod
    def h(tg: int) -> dict:
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    def bot_h(self) -> dict:
        return {"X-Bot-Token": BOT}

    async def post_ticket(self, tg, message="Экран покупки не открывается", screenshot=None):
        data = {"category": "bug", "message": message}
        files = {"screenshot": ("shot.png", screenshot, "image/png")} if screenshot is not None else None
        return await self.client.post("/api/v1/support/tickets", headers=self.h(tg), data=data, files=files)

    async def test_owner_only_list_reply_close(self):
        owner = await self.user(is_owner=True, username="boss")
        admin = await self.user(is_admin=True, username="mod")
        player = await self.user(username="ann", first_name="Анна")
        created = await self.post_ticket(player, message="кнопка вывода не нажимается")
        self.assertEqual(created.status_code, 201, created.text)
        tid = created.json()["id"]

        for tg in (admin, player):
            listed = await self.client.get("/api/v1/admin/support/tickets", headers=self.h(tg))
            self.assertEqual(listed.status_code, 403, listed.text)
            reply = await self.client.post(
                f"/api/v1/admin/support/tickets/{tid}/reply",
                headers=self.h(tg),
                json={"text": "смотрим", "expected_status": "open"},
            )
            self.assertEqual(reply.status_code, 403, reply.text)
            closed = await self.client.post(f"/api/v1/admin/support/tickets/{tid}/close", headers=self.h(tg))
            self.assertEqual(closed.status_code, 403, closed.text)

        listed = await self.client.get("/api/v1/admin/support/tickets?status=open", headers=self.h(owner))
        self.assertEqual(listed.status_code, 200, listed.text)
        body = listed.json()
        self.assertEqual(body["open_count"], 1)
        self.assertEqual(len(body["items"]), 1)
        item = body["items"][0]
        self.assertEqual(item["id"], tid)
        self.assertEqual(item["status"], "open")
        self.assertEqual(item["message"], "кнопка вывода не нажимается")
        self.assertIsInstance(item["author"]["id"], int)
        self.assertIn("username", item["author"])
        self.assertIn("display_name", item["author"])
        self.assertNotIn("telegram_id", item["author"])
        self.assertNotIn("telegram_id", item)
        self.assertNotIn("chat_id", item)
        self.assertNotIn("chat_message_id", item)

    async def test_list_filters_newest_first(self):
        owner = await self.user(is_owner=True)
        player = await self.user()
        first = await self.post_ticket(player, message="первое открытое обращение")
        self.assertEqual(first.status_code, 201, first.text)
        async with self.S() as s:
            row = await s.get(SupportTicket, first.json()["id"])
            row.created_at = svc.utcnow() - timedelta(minutes=5)
            await s.commit()
        second = await self.post_ticket(player, message="второе открытое обращение")
        self.assertEqual(second.status_code, 201, second.text)
        rr = await self.client.post(
            f"/api/v1/support/internal/tickets/{first.json()['id']}/reply",
            headers=self.bot_h(),
            json={"reply_text": "из чата"},
        )
        self.assertEqual(rr.status_code, 200, rr.text)

        opened = (await self.client.get("/api/v1/admin/support/tickets?status=open", headers=self.h(owner))).json()
        self.assertEqual([i["id"] for i in opened["items"]], [second.json()["id"]])
        answered = (await self.client.get("/api/v1/admin/support/tickets?status=answered", headers=self.h(owner))).json()
        self.assertEqual([i["id"] for i in answered["items"]], [first.json()["id"]])
        all_rows = (await self.client.get("/api/v1/admin/support/tickets?status=all", headers=self.h(owner))).json()
        self.assertEqual([i["id"] for i in all_rows["items"]], [second.json()["id"], first.json()["id"]])
        bad = await self.client.get("/api/v1/admin/support/tickets?status=weird", headers=self.h(owner))
        self.assertEqual(bad.status_code, 400)

    async def test_reply_from_app_notifies_player_and_chat(self):
        owner = await self.user(is_owner=True)
        player = await self.user(lang="ru", first_name="Игорь")
        created = await self.post_ticket(player, message="не пришло пополнение сегодня")
        self.assertEqual(created.status_code, 201, created.text)
        tid = created.json()["id"]
        async with self.S() as s:
            row = await s.get(SupportTicket, tid)
            mid = row.chat_message_id
        self.assertIsNotNone(mid)

        FakeTg.calls = []
        reply = await self.client.post(
            f"/api/v1/admin/support/tickets/{tid}/reply",
            headers=self.h(owner),
            json={"text": "Проверяем платёж", "expected_status": "open"},
        )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["ticket"]["status"], "answered")
        self.assertEqual(reply.json()["ticket"]["reply_text"], "Проверяем платёж")
        self.assertTrue(reply.json()["delivered"])

        player_msgs = [c for c in _calls("/sendMessage") if c["json"] and c["json"].get("chat_id") == player]
        self.assertEqual(len(player_msgs), 1)
        self.assertEqual(player_msgs[0]["json"]["text"], f"Ответ поддержки по обращению #{tid}:\n\nПроверяем платёж")

        edits = _calls("/editMessageReplyMarkup")
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["json"]["chat_id"], CHAT)
        self.assertEqual(edits[0]["json"]["message_id"], mid)
        self.assertEqual(edits[0]["json"]["reply_markup"], {"inline_keyboard": []})

        notes = [c for c in _calls("/sendMessage") if c["json"] and c["json"].get("chat_id") == CHAT]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["json"]["text"], f"Тикет #{tid} — ответ отправлен из приложения")
        self.assertEqual(notes[0]["json"].get("message_thread_id"), 11)

        mine = (await self.client.get("/api/v1/support/tickets", headers=self.h(player))).json()["items"][0]
        self.assertEqual((mine["status"], mine["reply_text"]), ("answered", "Проверяем платёж"))

    async def test_close_from_app_and_conflict(self):
        owner = await self.user(is_owner=True)
        player = await self.user()
        created = await self.post_ticket(player, message="закроем это обращение из приложения")
        tid = created.json()["id"]

        FakeTg.calls = []
        closed = await self.client.post(f"/api/v1/admin/support/tickets/{tid}/close", headers=self.h(owner))
        self.assertEqual(closed.status_code, 200, closed.text)
        self.assertEqual(closed.json()["status"], "closed")
        self.assertEqual(len(_calls("/editMessageReplyMarkup")), 1)
        notes = [c for c in _calls("/sendMessage") if c["json"] and c["json"].get("chat_id") == CHAT]
        self.assertEqual(notes[-1]["json"]["text"], f"Тикет #{tid} закрыт из приложения")

        again = await self.client.post(f"/api/v1/admin/support/tickets/{tid}/close", headers=self.h(owner))
        self.assertEqual(again.status_code, 409, again.text)
        detail = again.json()["detail"]
        self.assertEqual(detail["code"], "already_closed")
        self.assertEqual(detail["ticket"]["status"], "closed")

        reply_closed = await self.client.post(
            f"/api/v1/admin/support/tickets/{tid}/reply",
            headers=self.h(owner),
            json={"text": "уже поздно", "expected_status": "closed"},
        )
        self.assertEqual(reply_closed.status_code, 409, reply_closed.text)
        self.assertEqual(reply_closed.json()["detail"]["code"], "already_closed")

    async def test_reply_conflict_when_chat_answered_first(self):
        owner = await self.user(is_owner=True)
        player = await self.user()
        created = await self.post_ticket(player, message="ответ сначала уйдёт из чата")
        tid = created.json()["id"]
        chat = await self.client.post(
            f"/api/v1/support/internal/tickets/{tid}/reply",
            headers=self.bot_h(),
            json={"reply_text": "ответ из закрытого чата"},
        )
        self.assertEqual(chat.status_code, 200, chat.text)

        conflict = await self.client.post(
            f"/api/v1/admin/support/tickets/{tid}/reply",
            headers=self.h(owner),
            json={"text": "ответ из приложения", "expected_status": "open"},
        )
        self.assertEqual(conflict.status_code, 409, conflict.text)
        detail = conflict.json()["detail"]
        self.assertEqual(detail["code"], "status_conflict")
        self.assertEqual(detail["ticket"]["status"], "answered")
        self.assertEqual(detail["ticket"]["reply_text"], "ответ из закрытого чата")

        follow = await self.client.post(
            f"/api/v1/admin/support/tickets/{tid}/reply",
            headers=self.h(owner),
            json={"text": "досылаем уточнение", "expected_status": "answered"},
        )
        self.assertEqual(follow.status_code, 200, follow.text)
        self.assertEqual(follow.json()["ticket"]["reply_text"], "досылаем уточнение")

    async def test_telegram_errors_do_not_break_app_reply(self):
        owner = await self.user(is_owner=True)
        player = await self.user()
        created = await self.post_ticket(player, message="телеграм потом откажет в правке")
        tid = created.json()["id"]
        with mock.patch("app.services.tg_notify._async_client", FailEditTg):
            reply = await self.client.post(
                f"/api/v1/admin/support/tickets/{tid}/reply",
                headers=self.h(owner),
                json={"text": "ответ всё равно сохранится", "expected_status": "open"},
            )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["ticket"]["status"], "answered")
        async with self.S() as s:
            row = await s.get(SupportTicket, tid)
            self.assertEqual(row.reply_text, "ответ всё равно сохранится")

    async def test_screenshot_flag_in_owner_list(self):
        owner = await self.user(is_owner=True)
        player = await self.user()
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
        created = await self.post_ticket(player, message="скрин ошибки на экране", screenshot=png)
        self.assertEqual(created.status_code, 201, created.text)
        listed = (await self.client.get("/api/v1/admin/support/tickets?status=open", headers=self.h(owner))).json()
        self.assertTrue(listed["items"][0]["has_screenshot"])
