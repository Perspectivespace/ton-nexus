"""Темы закрытого чата поддержки: автосоздание, кеш, фолбэк, четыре потока (issue #236).

Запуск из папки backend: python -m pytest tests/test_support_topics.py
"""

from __future__ import annotations

import asyncio
import json
import unittest
from unittest import mock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, settings
from app.db.base import Base
from app.models.economy import EconomySetting
from app.services import support_topics as topics
from app.services import tg_notify

BOT = "test-bot-token-support-topics"
CHAT = -1001999000444  # условный id закрытого чата, не настоящий
OTHER_CHAT = -1001999000555
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24

TOPIC_IDS = {"Тикеты": 11, "Жалобы": 12, "Выводы": 13, "Алерты": 14}


class FakeTg:
    calls: list[dict] = []
    create_ok = True
    send_thread_missing_once = False
    create_delay = 0.0
    next_thread = 100

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None

    async def post(self, url, json=None, data=None, files=None):
        FakeTg.calls.append({"url": url, "json": json, "data": data, "files": files})
        if str(url).endswith("/createForumTopic"):
            if FakeTg.create_delay:
                await asyncio.sleep(FakeTg.create_delay)
            if not FakeTg.create_ok:
                return FakeTg.Err(400, "Bad Request: not enough rights to manage topics")
            name = (json or {}).get("name")
            tid = TOPIC_IDS.get(name)
            if tid is None:
                FakeTg.next_thread += 1
                tid = FakeTg.next_thread
            return FakeTg.Topic(tid)
        thread = None
        if json:
            thread = json.get("message_thread_id")
        elif data:
            raw = data.get("message_thread_id")
            thread = int(raw) if raw else None
        if FakeTg.send_thread_missing_once and thread:
            FakeTg.send_thread_missing_once = False
            return FakeTg.Err(400, "Bad Request: message thread not found")
        n = sum(
            1
            for c in FakeTg.calls
            if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
        )
        return FakeTg.Ok(1000 + n)

    class Ok:
        def __init__(self, mid):
            self.status_code = 200
            self._mid = mid

        def json(self):
            return {"ok": True, "result": {"message_id": self._mid}}

    class Topic:
        def __init__(self, tid):
            self.status_code = 200
            self._tid = tid

        def json(self):
            return {"ok": True, "result": {"message_thread_id": self._tid, "name": "topic"}}

    class Err:
        def __init__(self, status, description):
            self.status_code = status
            self._description = description

        def json(self):
            return {"ok": False, "error_code": self.status_code, "description": self._description}


def _sends() -> list[dict]:
    return [
        c
        for c in FakeTg.calls
        if str(c["url"]).endswith("/sendMessage") or str(c["url"]).endswith("/sendPhoto")
    ]


def _creates() -> list[dict]:
    return [c for c in FakeTg.calls if str(c["url"]).endswith("/createForumTopic")]


class ConfigTopicTest(unittest.TestCase):
    def test_empty_topic_env_is_none(self):
        self.assertIsNone(Settings._parse_support_chat_id(None))
        self.assertIsNone(Settings._parse_support_chat_id(""))
        self.assertIsNone(Settings._parse_support_chat_id("   "))
        self.assertEqual(Settings._parse_support_chat_id(" 17 "), 17)


class TgNotifyThreadTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        FakeTg.calls = []
        FakeTg.create_ok = True
        FakeTg.send_thread_missing_once = False
        FakeTg.create_delay = 0.0
        self.patches = [
            mock.patch.object(settings, "telegram_bot_token", BOT),
            mock.patch("app.services.tg_notify._async_client", FakeTg),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    async def test_thread_id_only_when_positive(self):
        await tg_notify.send_chat_message(CHAT, "hello")
        self.assertNotIn("message_thread_id", FakeTg.calls[-1]["json"])
        await tg_notify.send_chat_message(CHAT, "hello", message_thread_id=0)
        self.assertNotIn("message_thread_id", FakeTg.calls[-1]["json"])
        await tg_notify.send_chat_message(CHAT, "hello", message_thread_id=11)
        self.assertEqual(FakeTg.calls[-1]["json"]["message_thread_id"], 11)
        await tg_notify.send_photo(CHAT, PNG, filename="a.png", mime="image/png", message_thread_id=12)
        self.assertEqual(FakeTg.calls[-1]["data"]["message_thread_id"], "12")

    async def test_create_forum_topic_returns_thread_id(self):
        tid = await tg_notify.create_forum_topic(CHAT, "Тикеты")
        self.assertEqual(tid, 11)
        self.assertEqual(_creates()[0]["json"]["name"], "Тикеты")

    async def test_missing_thread_flag(self):
        FakeTg.send_thread_missing_once = True
        mid = await tg_notify.send_chat_message(CHAT, "gone", message_thread_id=11)
        self.assertIsNone(mid)
        self.assertTrue(tg_notify.consume_thread_missing())
        self.assertFalse(tg_notify.consume_thread_missing())
        self.assertTrue(tg_notify.is_missing_thread_error(400, {"description": "Bad Request: message thread not found"}))
        self.assertFalse(tg_notify.is_missing_thread_error(403, {"description": "message thread not found"}))


class SupportTopicsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        topics.reset()
        self.addCleanup(topics.reset)
        FakeTg.calls = []
        FakeTg.create_ok = True
        FakeTg.send_thread_missing_once = False
        FakeTg.create_delay = 0.0
        FakeTg.next_thread = 100
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)
        self.patches = [
            mock.patch.object(settings, "telegram_bot_token", BOT),
            mock.patch.object(settings, "support_chat_id", CHAT),
            mock.patch.object(settings, "support_topic_tickets", None),
            mock.patch.object(settings, "support_topic_reports", None),
            mock.patch.object(settings, "support_topic_withdraws", None),
            mock.patch.object(settings, "support_topic_alerts", None),
            mock.patch("app.services.tg_notify._async_client", FakeTg),
            mock.patch("app.db.session.SessionLocal", self.S),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    async def _stored(self) -> dict:
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == topics.STORE_KEY))
            self.assertIsNotNone(row)
            return json.loads(row.value_json)

    async def test_autocreate_and_cache_in_db(self):
        async with self.S() as s:
            mid = await topics.send_support_message("tickets", "Тикет #1", db=s)
            await s.commit()
        self.assertIsNotNone(mid)
        self.assertEqual(len(_creates()), 1)
        self.assertEqual(_creates()[0]["json"]["name"], "Тикеты")
        self.assertEqual(_sends()[0]["json"]["message_thread_id"], 11)
        stored = await self._stored()
        self.assertEqual(stored["chat_id"], CHAT)
        self.assertEqual(stored["topics"]["tickets"], 11)

        FakeTg.calls = []
        async with self.S() as s:
            await topics.send_support_message("tickets", "Тикет #2", db=s)
        self.assertEqual(_creates(), [])
        self.assertEqual(_sends()[0]["json"]["message_thread_id"], 11)

    async def test_manual_override_skips_create(self):
        with mock.patch.object(settings, "support_topic_reports", 77):
            async with self.S() as s:
                await topics.send_support_message("reports", "Жалоба #1", db=s)
        self.assertEqual(_creates(), [])
        self.assertEqual(_sends()[0]["json"]["message_thread_id"], 77)
        async with self.S() as s:
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == topics.STORE_KEY))
            self.assertIsNone(row)

    async def test_chat_id_change_recreates_topics(self):
        async with self.S() as s:
            await topics.send_support_message("withdraws", "Вывод #1", db=s)
            await s.commit()
        stored = await self._stored()
        self.assertEqual(stored["topics"]["withdraws"], 13)

        topics.reset()
        FakeTg.calls = []
        with mock.patch.object(settings, "support_chat_id", OTHER_CHAT):
            async with self.S() as s:
                await topics.send_support_message("withdraws", "Вывод #2", db=s)
                await s.commit()
        self.assertEqual(len(_creates()), 1)
        self.assertEqual(_sends()[0]["json"]["chat_id"], OTHER_CHAT)
        stored = await self._stored()
        self.assertEqual(stored["chat_id"], OTHER_CHAT)
        self.assertEqual(stored["topics"]["withdraws"], 13)

    async def test_recreate_deleted_topic_once(self):
        async with self.S() as s:
            await topics.send_support_message("tickets", "Тикет #1", db=s)
            await s.commit()
        FakeTg.calls = []
        FakeTg.send_thread_missing_once = True
        async with self.S() as s:
            mid = await topics.send_support_message("tickets", "Тикет #2", db=s)
            await s.commit()
        self.assertIsNotNone(mid)
        self.assertEqual(len(_creates()), 1)
        sends = _sends()
        self.assertEqual(len(sends), 2)
        self.assertEqual(sends[0]["json"]["message_thread_id"], 11)
        self.assertEqual(sends[1]["json"]["message_thread_id"], 11)
        stored = await self._stored()
        self.assertEqual(stored["topics"]["tickets"], 11)

    async def test_fallback_general_when_create_fails(self):
        FakeTg.create_ok = False
        async with self.S() as s:
            mid = await topics.send_support_message("alerts", "Алерт · сервер 5xx", db=s)
        self.assertIsNotNone(mid)
        self.assertEqual(len(_creates()), 1)
        self.assertNotIn("message_thread_id", _sends()[0]["json"])

    async def test_parallel_calls_create_topic_once(self):
        FakeTg.create_delay = 0.05

        async def _one(n: int):
            async with self.S() as s:
                mid = await topics.send_support_message("tickets", f"Тикет #{n}", db=s)
                await s.commit()
                return mid

        results = await asyncio.gather(_one(1), _one(2), _one(3))
        self.assertTrue(all(results))
        self.assertEqual(len(_creates()), 1)
        self.assertEqual(len(_sends()), 3)
        for call in _sends():
            self.assertEqual(call["json"]["message_thread_id"], 11)

    async def test_four_streams_use_named_topics(self):
        async with self.S() as s:
            await topics.send_support_message("tickets", "Тикет #1", db=s)
            await topics.send_support_message("reports", "Жалоба #1", db=s)
            await topics.send_support_message("withdraws", "Вывод #1", db=s)
            await topics.send_support_message("alerts", "Алерт · сервер 5xx", db=s)
            await topics.send_support_photo(
                "tickets",
                PNG,
                filename="ticket-1.png",
                mime="image/png",
                caption="Тикет #1",
                db=s,
            )
            await s.commit()
        names = [c["json"]["name"] for c in _creates()]
        self.assertEqual(names, ["Тикеты", "Жалобы", "Выводы", "Алерты"])
        threads = []
        for call in _sends():
            payload = call["json"] or call["data"]
            threads.append(int(payload["message_thread_id"]))
        self.assertEqual(threads, [11, 12, 13, 14, 11])
        stored = await self._stored()
        self.assertEqual(
            stored["topics"],
            {"tickets": 11, "reports": 12, "withdraws": 13, "alerts": 14},
        )

    async def test_alerts_open_short_session_without_db(self):
        mid = await topics.send_support_message("alerts", "Алерт · всплеск ошибок клиента")
        self.assertIsNotNone(mid)
        self.assertEqual(_creates()[0]["json"]["name"], "Алерты")
        self.assertEqual(_sends()[0]["json"]["message_thread_id"], 14)
        stored = await self._stored()
        self.assertEqual(stored["topics"]["alerts"], 14)

    async def test_db_write_failure_does_not_break_send(self):
        async def boom(*_a, **_k):
            raise RuntimeError("db down")

        with mock.patch.object(topics, "_write_topics", boom):
            async with self.S() as s:
                mid = await topics.send_support_message("tickets", "Тикет #9", db=s)
        self.assertIsNotNone(mid)
        self.assertEqual(_sends()[0]["json"]["message_thread_id"], 11)


if __name__ == "__main__":
    unittest.main()
