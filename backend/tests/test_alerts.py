"""Алерты владельцу: 5xx сервера и всплески ошибок клиента (issue #234).

Часы и отправитель подменяются, паузы проверяются без реального ожидания.
Запуск из папки backend: python -m pytest tests/test_alerts.py
"""

from __future__ import annotations

import unittest
from unittest import mock

from app.core.config import settings
from app.services import alerts
from app.services.alerts import Server5xxAlertMiddleware

BOT = "test-bot-token-owner-alerts"
CHAT = -1001999000333  # условный id закрытого чата, не настоящий


class FakeClock:
    def __init__(self, t: float = 1_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeSender:
    def __init__(self) -> None:
        self.messages: list[str] = []

    async def __call__(self, text: str) -> None:
        self.messages.append(text)


class BoomSender:
    async def __call__(self, text: str) -> None:
        raise RuntimeError("telegram down")


async def _drain() -> None:
    await alerts.flush()


class AlertStateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        alerts.reset()
        self.addCleanup(alerts.reset)
        self.clock = FakeClock()
        self.sender = FakeSender()
        alerts.configure(clock=self.clock, sender=self.sender)

    async def test_first_5xx_alerts_immediately(self) -> None:
        alerts.record_server_5xx("GET", "/api/v1/wallet", 500)
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        text = self.sender.messages[0]
        self.assertTrue(text.startswith("Алерт · сервер 5xx"))
        self.assertFalse(text.startswith("Тикет #"))
        self.assertFalse(text.startswith("Жалоба #"))
        self.assertIn("GET /api/v1/wallet → 500", text)
        self.assertIn("Сбоев: 1", text)
        self.assertIn("МСК", text)

    async def test_5xx_during_cooldown_accumulate_without_send(self) -> None:
        alerts.record_server_5xx("GET", "/api/v1/a", 500)
        await _drain()
        self.sender.messages.clear()
        self.clock.advance(10)
        alerts.record_server_5xx("POST", "/api/v1/b", 502)
        self.clock.advance(20)
        alerts.record_server_5xx("GET", "/api/v1/c", 503)
        await _drain()
        self.assertEqual(self.sender.messages, [])

    async def test_5xx_after_cooldown_sends_count_and_last_path(self) -> None:
        alerts.record_server_5xx("GET", "/api/v1/a", 500)
        await _drain()
        self.sender.messages.clear()
        self.clock.advance(30)
        alerts.record_server_5xx("POST", "/api/v1/b", 502)
        alerts.record_server_5xx("GET", "/api/v1/c?token=secret", 503)
        await _drain()
        self.assertEqual(self.sender.messages, [])
        self.clock.advance(alerts.SERVER_5XX_COOLDOWN_S)
        alerts.record_server_5xx("PUT", "/api/v1/wallet?initData=abc", 500)
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        text = self.sender.messages[0]
        self.assertIn("Сбоев: 3", text)
        self.assertIn("PUT /api/v1/wallet → 500", text)
        self.assertNotIn("token=secret", text)
        self.assertNotIn("initData", text)
        self.assertNotIn("?", text)

    async def test_health_paths_are_excluded(self) -> None:
        alerts.record_server_5xx("GET", "/health", 500)
        alerts.record_server_5xx("GET", "/api/v1/health", 503)
        alerts.record_server_5xx("HEAD", "/api/v1/health?ready=1", 503)
        await _drain()
        self.assertEqual(self.sender.messages, [])
        alerts.record_server_5xx("GET", "/api/v1/wallet", 500)
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)

    async def test_path_strips_query_string(self) -> None:
        alerts.record_server_5xx("GET", "/api/v1/foo?tgWebAppData=secret&hash=abc", 500)
        await _drain()
        text = self.sender.messages[0]
        self.assertIn("GET /api/v1/foo → 500", text)
        self.assertNotIn("tgWebAppData", text)
        self.assertNotIn("secret", text)

    async def test_empty_support_chat_is_silent(self) -> None:
        alerts.reset()
        alerts.configure(clock=self.clock)
        with mock.patch.object(settings, "support_chat_id", None), mock.patch.object(
            settings, "telegram_bot_token", BOT
        ):
            alerts.record_server_5xx("GET", "/api/v1/wallet", 500)
            await _drain()

    async def test_tg_notify_error_is_logged_and_swallowed(self) -> None:
        alerts.reset()
        alerts.configure(clock=self.clock)

        async def boom(*_a, **_k):
            raise RuntimeError("telegram down")

        with mock.patch.object(settings, "support_chat_id", CHAT), mock.patch.object(
            settings, "telegram_bot_token", BOT
        ), mock.patch("app.services.support_topics._cached_or_stored", mock.AsyncMock(return_value=None)), mock.patch(
            "app.services.tg_notify.create_forum_topic", mock.AsyncMock(return_value=None)
        ), mock.patch(
            "app.services.tg_notify.send_chat_message", boom
        ):
            with self.assertLogs("app.services.alerts", "WARNING"):
                alerts.record_server_5xx("GET", "/api/v1/wallet", 500)
                await _drain()

    async def test_injected_sender_error_is_logged(self) -> None:
        alerts.configure(sender=BoomSender())
        with self.assertLogs("app.services.alerts", "WARNING"):
            alerts.record_server_5xx("GET", "/api/v1/wallet", 500)
            await _drain()

    async def test_nineteen_client_errors_do_not_alert(self) -> None:
        for i in range(19):
            alerts.record_client_error(f"fp{i}", f"err {i}", "/miner")
        await _drain()
        self.assertEqual(self.sender.messages, [])

    async def test_twentieth_client_error_alerts_with_stats(self) -> None:
        for i in range(15):
            alerts.record_client_error("fp-a", "TypeError: boom", "/miner")
        for i in range(5):
            alerts.record_client_error(f"fp-b{i}", "other", "/wallet")
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        text = self.sender.messages[0]
        self.assertTrue(text.startswith("Алерт · всплеск ошибок клиента"))
        self.assertFalse(text.startswith("Тикет #"))
        self.assertFalse(text.startswith("Жалоба #"))
        self.assertIn("Отчётов за 5 мин: 20", text)
        self.assertIn("Групп: 6", text)
        self.assertIn("Частая ошибка: TypeError: boom", text)
        self.assertIn("МСК", text)

    async def test_client_burst_during_cooldown_does_not_alert(self) -> None:
        for i in range(20):
            alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.sender.messages.clear()
        self.clock.advance(60)
        for i in range(20):
            alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.assertEqual(self.sender.messages, [])

    async def test_old_client_errors_leave_the_window(self) -> None:
        for i in range(19):
            alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.clock.advance(alerts.CLIENT_ERROR_WINDOW_S + 1)
        alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.assertEqual(self.sender.messages, [])
        for i in range(19):
            alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        self.assertIn("Отчётов за 5 мин: 20", self.sender.messages[0])

    async def test_client_burst_after_cooldown_alerts_again(self) -> None:
        for i in range(20):
            alerts.record_client_error("fp", "boom", "/miner")
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        self.sender.messages.clear()
        self.clock.advance(alerts.CLIENT_ERROR_COOLDOWN_S)
        for i in range(20):
            alerts.record_client_error("fp2", "again", "/wallet")
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        self.assertIn("Частая ошибка: again", self.sender.messages[0])


class MiddlewareTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        alerts.reset()
        self.addCleanup(alerts.reset)
        self.clock = FakeClock()
        self.sender = FakeSender()
        alerts.configure(clock=self.clock, sender=self.sender)

    async def _call(self, app, path: str = "/api/v1/wallet", method: str = "GET"):
        messages: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        scope = {"type": "http", "method": method, "path": path, "headers": [], "query_string": b""}
        await Server5xxAlertMiddleware(app)(scope, receive, send)
        return messages

    async def test_response_5xx_is_recorded(self) -> None:
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 500, "headers": []})
            await send({"type": "http.response.body", "body": b"err"})

        await self._call(app)
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        self.assertIn("GET /api/v1/wallet → 500", self.sender.messages[0])

    async def test_unhandled_exception_is_recorded_and_reraised(self) -> None:
        async def app(scope, receive, send):
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            await self._call(app, path="/api/v1/crash")
        await _drain()
        self.assertEqual(len(self.sender.messages), 1)
        self.assertIn("GET /api/v1/crash → 500", self.sender.messages[0])

    async def test_health_5xx_is_not_recorded(self) -> None:
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 503, "headers": []})
            await send({"type": "http.response.body", "body": b"{}"})

        await self._call(app, path="/api/v1/health")
        await self._call(app, path="/health")
        await _drain()
        self.assertEqual(self.sender.messages, [])

    async def test_4xx_is_not_recorded(self) -> None:
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        await self._call(app)
        await _drain()
        self.assertEqual(self.sender.messages, [])


class ClientErrorsHookTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        alerts.reset()
        self.addCleanup(alerts.reset)
        self.clock = FakeClock()
        self.sender = FakeSender()
        alerts.configure(clock=self.clock, sender=self.sender)

    async def test_accepted_record_counts_toward_burst(self) -> None:
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.db.base import Base
        from app.services import client_errors as svc

        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with Session() as s:
                for i in range(20):
                    await svc.record(s, kind="error", message="hook boom", route="/miner")
            await _drain()
        finally:
            await engine.dispose()
        self.assertEqual(len(self.sender.messages), 1)
        self.assertIn("Отчётов за 5 мин: 20", self.sender.messages[0])
        self.assertIn("Частая ошибка: hook boom", self.sender.messages[0])


if __name__ == "__main__":
    unittest.main()
