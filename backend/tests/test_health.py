"""Аптайм-проверка GET/HEAD /api/v1/health: API + PostgreSQL (SELECT 1), без авторизации."""

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

import httpx

from app import main
from app.services import rate_limit as rl


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")


class ApiHealthTest(unittest.IsolatedAsyncioTestCase):
    async def test_get_ok_when_db_ok(self):
        async def ok():
            return None

        with mock.patch.object(main, "_check_db", ok):
            async with _client() as c:
                r = await c.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "db": "ok"})
        self.assertEqual(r.headers.get("cache-control"), "no-store")

    async def test_head_ok_empty_body(self):
        async def ok():
            return None

        with mock.patch.object(main, "_check_db", ok):
            async with _client() as c:
                r = await c.head("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(r.content, b"")

    async def test_get_503_when_db_raises_without_details(self):
        detail = "connection refused for db-internal-host marker-xyz"

        async def boom():
            raise RuntimeError(detail)

        with mock.patch.object(main, "_check_db", boom):
            async with _client() as c:
                r = await c.get("/api/v1/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json(), {"status": "degraded", "db": "error"})
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertNotIn("marker-xyz", r.text)
        self.assertNotIn("RuntimeError", r.text)
        self.assertNotIn("Traceback", r.text)

    async def test_head_503_when_db_raises(self):
        async def boom():
            raise RuntimeError("down")

        with mock.patch.object(main, "_check_db", boom):
            async with _client() as c:
                r = await c.head("/api/v1/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        self.assertEqual(r.content, b"")

    async def test_get_503_when_db_times_out(self):
        async def slow():
            await asyncio.sleep(5)

        with mock.patch.object(main, "_check_db", slow), mock.patch.object(main, "HEALTH_DB_TIMEOUT_S", 0.05):
            async with _client() as c:
                r = await c.get("/api/v1/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json(), {"status": "degraded", "db": "error"})
        self.assertEqual(r.headers.get("cache-control"), "no-store")

    async def test_real_check_against_sqlite(self):
        """Настоящий _check_db: SELECT 1 через async engine (sqlite вместо PostgreSQL)."""
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import StaticPool

        eng = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        try:
            with mock.patch.object(main, "engine", eng):
                async with _client() as c:
                    r = await c.get("/api/v1/health")
        finally:
            await eng.dispose()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "db": "ok"})

    async def test_no_auth_required_and_legacy_health_unchanged(self):
        async def ok():
            return None

        with mock.patch.object(main, "_check_db", ok):
            async with _client() as c:
                r = await c.get("/api/v1/health", headers={"X-Telegram-Init-Data": "garbage"})
                legacy = await c.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.json()["status"], "ok")

    def test_not_rate_limited(self):
        self.assertIsNone(rl.classify_route("GET", "/api/v1/health"))
        self.assertIsNone(rl.classify_route("HEAD", "/api/v1/health"))


if __name__ == "__main__":
    unittest.main()
