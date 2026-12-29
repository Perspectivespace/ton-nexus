"""Релизы: разбор merge-коммита, номер, заметки игрокам, права деплоера."""

from __future__ import annotations

import itertools
import unittest
from datetime import datetime, timezone
from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.release import Release
from app.models.user import User
from app.services import releases as rel
from app.services.economy_seed import seed_economy

_TG = itertools.count(9500001)
PLAYER = 9510001
DEPLOYER = 9510002
ADMIN = 9510003

MERGE_SUBJECT = "Merge pull request #257 from Perspectivespace/cursor/owner-calc-guide-load-7639"
MERGE_BODY = "Фикс `/owner-calc`: загрузка настроек экономики\n"


class ParseCommitTest(unittest.TestCase):
    def test_merge_uses_pr_title_from_body(self):
        p = rel.parse_commit(MERGE_SUBJECT, MERGE_BODY)
        self.assertEqual(p["pr_number"], 257)
        self.assertEqual(p["pr_title"], "Фикс `/owner-calc`: загрузка настроек экономики")
        self.assertEqual(p["label"], "#257 Фикс `/owner-calc`: загрузка настроек экономики")
        self.assertNotIn("Perspectivespace", p["label"])
        self.assertNotIn("cursor/", p["label"])
        self.assertNotIn("from ", p["label"])

    def test_full_message_body_skips_subject_line(self):
        full = MERGE_SUBJECT + "\n\n" + MERGE_BODY
        p = rel.parse_commit(MERGE_SUBJECT, full)
        self.assertEqual(p["pr_title"], "Фикс `/owner-calc`: загрузка настроек экономики")

    def test_non_merge_strips_from_branch(self):
        p = rel.parse_commit("hotfix from Perspectivespace/cursor/secret-branch", "")
        self.assertIsNone(p["pr_number"])
        self.assertNotIn("Perspectivespace", p["label"])
        self.assertNotIn("cursor/", p["label"])
        self.assertIn("hotfix", p["label"])

    def test_merge_without_body_hides_repo(self):
        p = rel.parse_commit(MERGE_SUBJECT, "")
        self.assertEqual(p["pr_number"], 257)
        self.assertNotIn("Perspectivespace", p["label"])
        self.assertNotIn("from ", p["label"])

    def test_clean_notes_strips_html_and_limits_lines(self):
        raw = "<b>Первое</b>\n\n<script>alert(1)</script>второе\n" + "\n".join(f"п{i}" for i in range(20))
        out = rel.clean_notes(raw)
        self.assertNotIn("<", out)
        self.assertNotIn("script", out)
        self.assertLessEqual(len(out.splitlines()), rel.NOTES_LINES_MAX)
        self.assertTrue(out.startswith("Первое"))

    def test_en_falls_back_to_ru(self):
        self.assertEqual(rel.pick_notes("Привет", "", "en"), "Привет")
        self.assertEqual(rel.pick_notes("Привет", "Hello", "en"), "Hello")
        self.assertEqual(rel.pick_notes("", "Hello", "ru"), "Hello")


class RecordReleaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    async def test_increments_and_same_sha_does_not(self):
        async with self.S() as s:
            a, created = await rel.record_success(
                s, sha="a" * 40, subject=MERGE_SUBJECT, body=MERGE_BODY, notes_ru="Строка", notes_en=""
            )
            self.assertTrue(created)
            self.assertEqual(a.number, 1)
            b, created2 = await rel.record_success(s, sha="a" * 40, subject=MERGE_SUBJECT, body=MERGE_BODY)
            self.assertFalse(created2)
            self.assertEqual(b.number, 1)
            c, created3 = await rel.record_success(s, sha="b" * 40, subject="plain commit", body="")
            self.assertTrue(created3)
            self.assertEqual(c.number, 2)

    async def test_pending_notes_attach_once(self):
        async with self.S() as s:
            await rel.save_pending_notes(s, "Новое колесо", "New wheel")
            row, _ = await rel.record_success(s, sha="c" * 40, subject="x", body="")
            self.assertEqual(row.notes_ru, "Новое колесо")
            self.assertEqual(row.notes_en, "New wheel")
            pending = await rel.load_pending_notes(s)
            self.assertEqual(pending, {"notes_ru": "", "notes_en": ""})


class ReleasesApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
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
        for target, name, value in (
            (settings, "debug", True),
            (settings, "telegram_deployer_ids", str(DEPLOYER)),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    def _h(self, tg: int, lang: str | None = None) -> dict[str, str]:
        h = {"X-Telegram-Init-Data": f"dev:{tg}"}
        if lang:
            h["X-Lang"] = lang
        return h

    async def _user(self, tg: int, **flags) -> User:
        r = await self.client.get("/api/v1/me", headers=self._h(tg))
        self.assertEqual(r.status_code, 200, r.text)
        async with self.S() as s:
            if flags:
                from sqlalchemy import update

                await s.execute(update(User).where(User.telegram_id == tg).values(**flags))
                await s.commit()
            user = await s.scalar(select(User).where(User.telegram_id == tg))
            assert user is not None
            return user

    async def test_player_never_sees_sha_or_pr(self):
        await self._user(PLAYER)
        async with self.S() as s:
            await seed_economy(s)
            s.add(
                Release(
                    number=3,
                    deployed_at=datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
                    sha="d" * 40,
                    pr_number=257,
                    pr_title="secret title",
                    notes_ru="Колесо стало быстрее",
                    notes_en="",
                )
            )
            await s.commit()
        r = await self.client.get("/api/v1/releases/current", headers=self._h(PLAYER, "en"))
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["release"]["number"], 3)
        self.assertEqual(data["release"]["items"], ["Колесо стало быстрее"])
        blob = r.text
        self.assertNotIn("d" * 40, blob)
        self.assertNotIn("257", blob)
        self.assertNotIn("secret title", blob)
        self.assertNotIn("sha", blob)
        hist = await self.client.get("/api/v1/releases/history", headers=self._h(PLAYER))
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(hist.json()["items"][0]["items"], ["Колесо стало быстрее"])
        self.assertNotIn("sha", hist.text)

    async def test_empty_notes_hide_card(self):
        await self._user(PLAYER)
        async with self.S() as s:
            s.add(
                Release(
                    number=1,
                    deployed_at=datetime.now(timezone.utc),
                    sha="e" * 40,
                    notes_ru="",
                    notes_en="",
                )
            )
            await s.commit()
        r = await self.client.get("/api/v1/releases/current", headers=self._h(PLAYER))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["release"])
        self.assertEqual(r.json()["latest_number"], 1)
        hist = await self.client.get("/api/v1/releases/history", headers=self._h(PLAYER))
        self.assertEqual(hist.json()["items"], [])

    async def test_notes_only_deployer(self):
        await self._user(PLAYER)
        await self._user(ADMIN, is_admin=True)
        await self._user(DEPLOYER, is_deployer=True)
        r = await self.client.put(
            "/api/v1/admin/deploy/release-notes",
            headers=self._h(PLAYER),
            json={"notes_ru": "x", "notes_en": ""},
        )
        self.assertEqual(r.status_code, 403)
        r = await self.client.put(
            "/api/v1/admin/deploy/release-notes",
            headers=self._h(ADMIN),
            json={"notes_ru": "x", "notes_en": ""},
        )
        self.assertEqual(r.status_code, 403)
        r = await self.client.put(
            "/api/v1/admin/deploy/release-notes",
            headers=self._h(DEPLOYER),
            json={"notes_ru": "<i>Пункт</i>", "notes_en": "Item"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["notes_ru"], "Пункт")
        got = await self.client.get("/api/v1/admin/deploy/release-notes", headers=self._h(DEPLOYER))
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["notes_en"], "Item")
