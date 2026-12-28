"""Реферальная система: привязка, прогресс, автовыдача, настройки, сброс города."""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import time
import unittest
from decimal import Decimal
from unittest import mock
from urllib.parse import urlencode

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.balance import BalanceHistory
from app.models.economy import EconomySetting
from app.models.referral import ReferralReward
from app.models.user import User
from app.services import city_pause as cp
from app.services import levels
from app.services import referrals as ref
from app.services.economy_admin import EconomyAdminError, set_setting
from app.services.economy_seed import seed_economy

_TG = itertools.count(9400001)
OWNER = 9300001
INVITER_TG = 9300002
BOT_TOKEN = "123456:TEST-TOKEN-FOR-REFERRALS"


def _sign_init_data(user: dict, *, start_param: str | None = None) -> str:
    payload = {
        "auth_date": str(int(time.time())),
        "user": json.dumps(user, separators=(",", ":")),
    }
    if start_param:
        payload["start_param"] = start_param
    check = "\n".join(f"{k}={v}" for k, v in sorted(payload.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    payload["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(payload)


class ReferralUnitTest(unittest.TestCase):
    def test_parse_ref_code(self):
        self.assertEqual(ref.parse_ref_code("ref_12"), 12)
        self.assertIsNone(ref.parse_ref_code("ref_0"))
        self.assertIsNone(ref.parse_ref_code("district-rows"))
        self.assertIsNone(ref.parse_ref_code("12"))

    def test_progress_to_level_3(self):
        curve = {"base": 100, "growth": 1.35}
        current, target, pct = ref.xp_progress(curve, level=1, xp=0, target_level=3)
        self.assertEqual((current, target, pct), (0, 235, 0))
        current, target, pct = ref.xp_progress(curve, level=2, xp=35, target_level=3)
        self.assertEqual(target, 235)
        self.assertEqual(current, 135)
        self.assertEqual(pct, 57)
        current, target, pct = ref.xp_progress(curve, level=3, xp=0, target_level=3)
        self.assertEqual((current, target, pct), (235, 235, 100))

    def test_normalize_reward(self):
        self.assertEqual(ref.normalize({"ton": "0.05", "target_level": 3}), {"ton": "0.05", "target_level": 3})
        self.assertEqual(ref.normalize({"ton": 0, "target_level": 4})["ton"], "0")
        with self.assertRaises(ref.ReferralConfigError):
            ref.normalize({"ton": "-1", "target_level": 3})
        with self.assertRaises(ref.ReferralConfigError):
            ref.normalize({"ton": "0.05", "target_level": 1})
        with self.assertRaises(ref.ReferralConfigError):
            ref.normalize({"ton": "0.05", "target_level": 2.5})


class ReferralApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        cp.reset_state()
        self.addCleanup(cp.reset_state)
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
            (settings, "telegram_owner_ids", str(OWNER)),
            (settings, "telegram_bot_token", BOT_TOKEN),
            (settings, "telegram_bot_username", "nexus_test_bot"),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)
        async with self.S() as s:
            await seed_economy(s)

    def _h(self, tg: int, ref_code: str | None = None) -> dict[str, str]:
        headers = {"X-Telegram-Init-Data": f"dev:{tg}"}
        if ref_code:
            headers["X-Referral-Code"] = ref_code
        return headers

    async def _me(self, tg: int, ref_code: str | None = None) -> dict:
        r = await self.client.get("/api/v1/me", headers=self._h(tg, ref_code))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    async def _user(self, tg: int) -> User:
        async with self.S() as s:
            user = await s.scalar(select(User).where(User.telegram_id == tg))
            assert user is not None
            s.expunge(user)
            return user

    async def test_bind_by_header_and_query(self):
        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        await self._me(invitee_tg, f"ref_{inviter['id']}")
        bound = await self._user(invitee_tg)
        self.assertEqual(bound.referred_by_id, inviter["id"])

        other = await self._me(next(_TG))
        q_tg = next(_TG)
        r = await self.client.get(f"/api/v1/me?ref_code=ref_{other['id']}", headers=self._h(q_tg))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((await self._user(q_tg)).referred_by_id, other["id"])

    async def test_bind_by_start_param(self):
        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        init = _sign_init_data(
            {"id": invitee_tg, "first_name": "Гость", "username": "guest"},
            start_param=f"ref_{inviter['id']}",
        )
        with mock.patch.object(settings, "debug", False):
            r = await self.client.get("/api/v1/me", headers={"X-Telegram-Init-Data": init})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((await self._user(invitee_tg)).referred_by_id, inviter["id"])

    async def test_reject_self_missing_and_rebind(self):
        inviter = await self._me(INVITER_TG)
        self_tg = next(_TG)
        me = await self._me(self_tg)
        # самоприглашение: существующий игрок повторно не привязывается, даже своим кодом
        r = await self.client.get("/api/v1/me", headers=self._h(self_tg, f"ref_{me['id']}"))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone((await self._user(self_tg)).referred_by_id)

        newbie = next(_TG)
        await self._me(newbie, f"ref_{me['id']}")
        # повторный вход с чужим кодом не перепривязывает
        await self.client.get("/api/v1/me", headers=self._h(newbie, f"ref_{inviter['id']}"))
        self.assertEqual((await self._user(newbie)).referred_by_id, me["id"])

        missing = next(_TG)
        await self._me(missing, "ref_999999")
        self.assertIsNone((await self._user(missing)).referred_by_id)

        old = next(_TG)
        await self._me(old)
        await self.client.get("/api/v1/me", headers=self._h(old, f"ref_{inviter['id']}"))
        self.assertIsNone((await self._user(old)).referred_by_id)

        fresh = next(_TG)
        first = await self.client.get("/api/v1/me", headers=self._h(fresh, f"ref_{fresh}"))
        # код ещё не существует до создания; после создания id известен, но привязка только на первом входе
        self.assertEqual(first.status_code, 200)
        created = await self._user(fresh)
        await self.client.get("/api/v1/me", headers=self._h(fresh, f"ref_{created.id}"))
        self.assertIsNone((await self._user(fresh)).referred_by_id)

        junk = next(_TG)
        await self._me(junk, "not-a-ref")
        self.assertIsNone((await self._user(junk)).referred_by_id)

    async def test_self_invite_on_create_impossible_without_id_but_same_code_after_is_ignored(self):
        inviter = await self._me(INVITER_TG)
        newbie_tg = next(_TG)
        await self._me(newbie_tg, f"ref_{inviter['id']}")
        newbie = await self._user(newbie_tg)
        async with self.S() as s:
            user = await s.get(User, newbie.id)
            assert user is not None
            await ref.bind_new_user(s, user, f"ref_{user.id}")
            await s.commit()
            again = await s.get(User, newbie.id)
            assert again is not None
            self.assertEqual(again.referred_by_id, inviter["id"])

    async def test_progress_and_summary(self):
        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        await self._me(invitee_tg, f"ref_{inviter['id']}")
        invitee = await self._user(invitee_tg)
        async with self.S() as s:
            user = await s.get(User, invitee.id)
            assert user is not None
            await levels.add_xp(s, user, 135, "daily")
            await s.commit()

        r = await self.client.get("/api/v1/referrals", headers=self._h(INVITER_TG))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["ref_code"], f"ref_{inviter['id']}")
        self.assertEqual(body["bot_username"], "nexus_test_bot")
        self.assertEqual(body["invite_url"], f"https://t.me/nexus_test_bot?start=ref_{inviter['id']}")
        self.assertEqual(body["reward_ton"], "0.05")
        self.assertEqual(body["target_level"], 3)
        self.assertEqual(body["total_invited"], 1)
        self.assertEqual(body["rewarded_count"], 0)
        self.assertEqual(body["in_progress_count"], 1)
        row = body["invitees"][0]
        self.assertEqual(row["level"], 2)
        self.assertEqual(row["xp_current"], 135)
        self.assertEqual(row["xp_target"], 235)
        self.assertEqual(row["progress_pct"], 57)
        self.assertEqual(row["status"], "in_progress")
        self.assertNotIn("telegram_id", json.dumps(body))

        with mock.patch.object(settings, "telegram_bot_username", ""):
            empty = await self.client.get("/api/v1/referrals", headers=self._h(INVITER_TG))
        self.assertIsNone(empty.json()["bot_username"])
        self.assertIsNone(empty.json()["invite_url"])

    async def test_award_once_via_credit_on_level_3(self):
        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        await self._me(invitee_tg, f"ref_{inviter['id']}")
        invitee = await self._user(invitee_tg)
        async with self.S() as s:
            user = await s.get(User, invitee.id)
            host = await s.get(User, inviter["id"])
            assert user is not None and host is not None
            before = Decimal(host.balance)
            await levels.add_xp(s, user, 234, "task")
            await s.flush()
            mid = await s.get(User, inviter["id"])
            assert mid is not None
            self.assertEqual(Decimal(mid.balance), before)
            await levels.add_xp(s, user, 1, "task")
            await s.commit()

        async with self.S() as s:
            host = await s.get(User, inviter["id"])
            guest = await s.get(User, invitee.id)
            assert host is not None and guest is not None
            self.assertEqual(guest.level, 3)
            self.assertEqual(Decimal(host.balance), Decimal("0.05"))
            self.assertEqual(Decimal(guest.balance), Decimal("0"))
            n = int(await s.scalar(select(func.count()).select_from(ReferralReward)) or 0)
            self.assertEqual(n, 1)
            hist = (
                await s.scalars(select(BalanceHistory).where(BalanceHistory.user_id == host.id, BalanceHistory.balance_type == "referral"))
            ).all()
            self.assertEqual(len(hist), 1)
            self.assertEqual(Decimal(hist[0].amount), Decimal("0.05"))
            await levels.add_xp(s, guest, 50, "daily")
            await s.commit()
            host2 = await s.get(User, inviter["id"])
            assert host2 is not None
            self.assertEqual(Decimal(host2.balance), Decimal("0.05"))
            n2 = int(await s.scalar(select(func.count()).select_from(ReferralReward)) or 0)
            self.assertEqual(n2, 1)

        summary = (await self.client.get("/api/v1/referrals", headers=self._h(INVITER_TG))).json()
        self.assertEqual(summary["rewarded_count"], 1)
        self.assertEqual(summary["in_progress_count"], 0)
        self.assertEqual(summary["total_earned_ton"], "0.05")
        self.assertEqual(summary["invitees"][0]["status"], "rewarded")
        self.assertEqual(summary["invitees"][0]["progress_pct"], 100)

    async def test_zero_amount_skips_payout_and_owner_can_change_settings(self):
        await self._me(OWNER)
        async with self.S() as s:
            await s.execute(update(User).where(User.telegram_id == OWNER).values(is_owner=True))
            await s.commit()

        bad = await self.client.put(
            "/api/v1/economy/settings/referral_reward",
            json={"value": {"ton": "0.05", "target_level": 1}},
            headers=self._h(OWNER),
        )
        self.assertEqual(bad.status_code, 400, bad.text)

        saved = await self.client.put(
            "/api/v1/economy/settings/referral_reward",
            json={"value": {"ton": "0", "target_level": 3}},
            headers=self._h(OWNER),
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["value"]["ton"], "0")

        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        await self._me(invitee_tg, f"ref_{inviter['id']}")
        invitee = await self._user(invitee_tg)
        async with self.S() as s:
            user = await s.get(User, invitee.id)
            assert user is not None
            await levels.add_xp(s, user, 235, "task")
            await s.commit()
            host = await s.get(User, inviter["id"])
            assert host is not None
            self.assertEqual(Decimal(host.balance), Decimal("0"))
            n = int(await s.scalar(select(func.count()).select_from(ReferralReward)) or 0)
            self.assertEqual(n, 0)

        raised = await self.client.put(
            "/api/v1/economy/settings/referral_reward",
            json={"value": {"ton": "0.12", "target_level": 3}},
            headers=self._h(OWNER),
        )
        self.assertEqual(raised.status_code, 200, raised.text)
        async with self.S() as s:
            user = await s.get(User, invitee.id)
            assert user is not None
            await levels.add_xp(s, user, 1, "daily")
            await s.commit()
            host = await s.get(User, inviter["id"])
            assert host is not None
            self.assertEqual(Decimal(host.balance), Decimal("0.12"))

        listed = await self.client.get("/api/v1/economy/settings/referral_reward", headers=self._h(OWNER))
        self.assertEqual(listed.json()["value"]["target_level"], 3)
        self.assertEqual(listed.json()["value"]["ton"], "0.12")

        player_denied = await self.client.put(
            "/api/v1/economy/settings/referral_reward",
            json={"value": {"ton": "1", "target_level": 3}},
            headers=self._h(INVITER_TG),
        )
        self.assertEqual(player_denied.status_code, 403)

    async def test_admin_normalize_rejects_extra(self):
        async with self.S() as s:
            with self.assertRaises(EconomyAdminError):
                await set_setting(s, key="referral_reward", value={"ton": "0.05", "target_level": 3, "bonus": 1})

    async def test_city_reset_clears_referrals(self):
        inviter = await self._me(INVITER_TG)
        invitee_tg = next(_TG)
        await self._me(invitee_tg, f"ref_{inviter['id']}")
        invitee = await self._user(invitee_tg)
        async with self.S() as s:
            user = await s.get(User, invitee.id)
            assert user is not None
            await levels.add_xp(s, user, 235, "task")
            await s.commit()
        await self._me(OWNER)
        async with self.S() as s:
            await s.execute(update(User).where(User.telegram_id == OWNER).values(is_deployer=True, is_owner=True))
            await s.commit()
        reset = await self.client.post(
            "/api/v1/admin/city-reset",
            json={"phrase": "СБРОСИТЬ ГОРОД", "confirmed": True},
            headers=self._h(OWNER),
        )
        self.assertEqual(reset.status_code, 200, reset.text)
        async with self.S() as s:
            n = int(await s.scalar(select(func.count()).select_from(ReferralReward)) or 0)
            self.assertEqual(n, 0)
            guest = await s.scalar(select(User).where(User.telegram_id == invitee_tg))
            assert guest is not None
            self.assertIsNone(guest.referred_by_id)
            host = await s.scalar(select(User).where(User.telegram_id == INVITER_TG))
            assert host is not None
            self.assertEqual(Decimal(host.balance), Decimal("0"))
            kept = await s.scalar(select(EconomySetting).where(EconomySetting.key == "referral_reward"))
            self.assertIsNotNone(kept)
