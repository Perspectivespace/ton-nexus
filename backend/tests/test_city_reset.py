"""Полный сброс города: права деплоера, фраза, сохранение учёток и настроек, чеклист."""

from __future__ import annotations

import itertools
import json
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.achievement import AchievementAward
from app.models.balance import BalanceHistory
from app.models.city_ad import CityAd, CityAdSpot
from app.models.client_error import ClientError
from app.models.deposit import ChainCursor, TonDeposit
from app.models.economy import EconomySetting
from app.models.integrity import IntegrityEvent
from app.models.miner import Miner, MinerUpgradeLog
from app.models.promo import DailyCheckIn, PromoCode, PromoRedemption
from app.models.referral import ReferralReward
from app.models.release import Release
from app.models.role_change import RoleChange
from app.models.secret_promo import SecretPromoCampaign
from app.models.support_ticket import SupportTicket
from app.models.task import Task
from app.models.task_report import TaskReport
from app.models.tower import TowerGame
from app.models.user import User
from app.models.wallet import UserWallet
from app.models.withdraw import WithdrawRequest
from app.models.xp_event import XpEvent
from app.services import city_pause as cp
from app.services import city_reset as reset_svc
from app.services.economy_seed import seed_economy

_TG = itertools.count(9300001)
OWNER = 9200001
DEPLOYER = 9200002
PLAYER = 9200003
ADMIN = 9200004
AMBASSADOR = 9200005


class CityResetUnitTest(unittest.TestCase):
    def test_phrase_and_confirm(self):
        reset_svc.confirm_or_raise(phrase="СБРОСИТЬ ГОРОД", confirmed=True)
        with self.assertRaises(reset_svc.CityResetError):
            reset_svc.confirm_or_raise(phrase="сбросить город", confirmed=True)
        with self.assertRaises(reset_svc.CityResetError):
            reset_svc.confirm_or_raise(phrase="СБРОСИТЬ ГОРОД", confirmed=False)
        with self.assertRaises(reset_svc.CityResetError):
            reset_svc.confirm_or_raise(phrase="СБРОСИТЬ ГОРОД", confirmed="yes")


class CityResetApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        cp.reset_state()
        self.addCleanup(cp.reset_state)
        self.engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
        )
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
            (settings, "telegram_deployer_ids", str(DEPLOYER)),
            (settings, "support_chat_id", None),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    def _h(self, tg: int) -> dict[str, str]:
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    async def _ensure(self, tg: int, **flags) -> User:
        r = await self.client.get("/api/v1/me", headers=self._h(tg))
        self.assertEqual(r.status_code, 200, r.text)
        async with self.S() as s:
            if flags:
                await s.execute(update(User).where(User.telegram_id == tg).values(**flags))
                await s.commit()
            user = await s.scalar(select(User).where(User.telegram_id == tg))
            assert user is not None
            return user

    async def _seed_progress(self) -> dict[str, int]:
        owner = await self._ensure(OWNER, is_owner=True)
        deployer = await self._ensure(DEPLOYER, is_deployer=True)
        player = await self._ensure(
            PLAYER,
            balance=Decimal("12.5"),
            xp=40,
            level=4,
            focus_tokens=3,
            block_tokens=2,
            success_boost_bp=100,
            integrity=220,
            integrity_tier="unfriendly",
            ach_pin="tasks:10",
            is_admin=False,
        )
        admin = await self._ensure(ADMIN, is_admin=True)
        ambassador = await self._ensure(AMBASSADOR, is_ambassador=True)
        now = datetime.now(timezone.utc)
        async with self.S() as s:
            await seed_economy(s)
            row = await s.scalar(select(EconomySetting).where(EconomySetting.key == "miner_base_rate"))
            assert row is not None
            row.value_json = json.dumps({"ton_per_hour": "0.00011111"})
            miner = await s.scalar(select(Miner).where(Miner.user_id == player.id))
            assert miner is not None
            miner.power = 5
            miner.capacity = 4
            miner.status = "running"
            miner.pending_reward = Decimal("0.4")
            s.add(MinerUpgradeLog(miner_id=miner.id, user_id=player.id, cost=Decimal("0.02"), upgrade_type="power", success_chance_bp=7500, rolled_success=True))
            s.add(BalanceHistory(user_id=player.id, operation_type="credit", amount=Decimal("12.5"), balance_type="deposit", balance_after=Decimal("12.5")))
            s.add(BalanceHistory(user_id=player.id, operation_type="credit", amount=Decimal("0.1"), balance_type="prize_wheel", balance_after=Decimal("12.6")))
            s.add(XpEvent(user_id=player.id, amount=40, source="daily"))
            s.add(DailyCheckIn(user_id=player.id, check_date=date(2026, 12, 1), streak=3, reward_ton=Decimal("0.001")))
            s.add(AchievementAward(user_id=player.id, branch="tasks", tier=10, ton=Decimal("0"), xp=0, status="paid"))
            s.add(IntegrityEvent(user_id=player.id, event_type="manual_adjust", delta=-50, status="applied"))
            task = Task(creator_id=owner.id, title="Тест", description="описание", reward=Decimal("0.1"), total_slots=1)
            s.add(task)
            await s.flush()
            s.add(TaskReport(task_id=task.id, reporter_id=player.id, reason="spam"))
            promo = PromoCode(code="START", reward_ton=Decimal("0.1"), used_count=1)
            s.add(promo)
            await s.flush()
            s.add(PromoRedemption(promo_id=promo.id, user_id=player.id))
            s.add(SecretPromoCampaign(promo_id=promo.id, days=1, per_day=1, starts_at=now, ends_at=now))
            s.add(TonDeposit(tx_hash="a" * 64, user_id=player.id, amount_ton=Decimal("12.5"), status="credited"))
            s.add(WithdrawRequest(user_id=player.id, amount=Decimal("1"), wallet_address="UQ" + "A" * 46, status="pending"))
            s.add(TowerGame(user_id=player.id, seed=1, game_day=date(2026, 12, 1), started_at=now, status="finished", score=10))
            s.add(ClientError(fingerprint="f" * 64, kind="error", message="boom"))
            s.add(Release(number=1, deployed_at=now, sha="f" * 40, notes_ru="Пункт", notes_en="Item"))
            s.add(SupportTicket(user_id=player.id, category="bug", message="не открывается экран"))
            s.add(RoleChange(user_id=admin.id, actor_id=owner.id, role="admin", granted=True))
            s.add(
                UserWallet(
                    user_id=player.id,
                    address_raw="0:" + "ab" * 32,
                    address="UQ" + "B" * 46,
                    network="testnet",
                )
            )
            spot = await s.scalar(select(CityAdSpot).limit(1))
            if spot is None:
                spot = CityAdSpot(key="centre_line", format="line", title="Строка", district="centre")
                s.add(spot)
                await s.flush()
            s.add(
                CityAd(
                    advertiser_id=player.id,
                    spot_id=spot.id,
                    format="line",
                    title="Реклама",
                    color="cyan",
                    start_day=date(2026, 12, 1),
                    end_day=date(2026, 12, 1),
                    days=1,
                    price_day_nano=1,
                    total_nano=1,
                    paid_nano=1,
                )
            )
            s.add(ChainCursor(key="deposits", last_hash="b" * 64, lt=99))
            guest = User(telegram_id=next(_TG), first_name="Гость", referred_by_id=player.id)
            s.add(guest)
            await s.flush()
            s.add(Miner(user_id=guest.id))
            s.add(
                ReferralReward(
                    inviter_id=player.id,
                    invitee_id=guest.id,
                    target_level=3,
                    amount_ton=Decimal("0.05"),
                    awarded_at=now,
                )
            )
            await s.commit()
        return {
            "owner": owner.id,
            "deployer": deployer.id,
            "player": player.id,
            "admin": admin.id,
            "ambassador": ambassador.id,
        }

    async def test_preview_and_reset_forbidden_without_deploy(self):
        await self._ensure(PLAYER)
        await self._ensure(OWNER, is_owner=True)
        await self._ensure(ADMIN, is_admin=True)
        await self._ensure(AMBASSADOR, is_ambassador=True)
        for tg in (PLAYER, OWNER, ADMIN, AMBASSADOR):
            preview = await self.client.get("/api/v1/admin/city-reset/preview", headers=self._h(tg))
            self.assertEqual(preview.status_code, 403, preview.text)
            reset = await self.client.post(
                "/api/v1/admin/city-reset",
                json={"phrase": "СБРОСИТЬ ГОРОД", "confirmed": True},
                headers=self._h(tg),
            )
            self.assertEqual(reset.status_code, 403, reset.text)

    async def test_wrong_phrase_or_confirm_rejected(self):
        await self._ensure(DEPLOYER, is_deployer=True)
        bad_phrase = await self.client.post(
            "/api/v1/admin/city-reset",
            json={"phrase": "СБРОСИТЬ", "confirmed": True},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(bad_phrase.status_code, 400, bad_phrase.text)
        no_flag = await self.client.post(
            "/api/v1/admin/city-reset",
            json={"phrase": "СБРОСИТЬ ГОРОД", "confirmed": False},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(no_flag.status_code, 400, no_flag.text)

    async def test_full_reset_wipes_progress_keeps_accounts(self):
        ids = await self._seed_progress()
        preview = await self.client.get("/api/v1/admin/city-reset/preview", headers=self._h(DEPLOYER))
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["phrase"], "СБРОСИТЬ ГОРОД")
        self.assertGreaterEqual(body["summary"]["users"], 5)
        self.assertGreaterEqual(body["summary"]["nonzero_balances"], 1)
        self.assertGreaterEqual(body["summary"]["tasks"], 1)
        self.assertGreaterEqual(body["summary"]["tickets"], 1)

        reset = await self.client.post(
            "/api/v1/admin/city-reset",
            json={"phrase": "СБРОСИТЬ ГОРОД", "confirmed": True},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(reset.status_code, 200, reset.text)
        out = reset.json()
        self.assertTrue(out["ok"])
        self.assertTrue(out["city_paused"])
        self.assertTrue(out["checklist_active"])
        self.assertIn("Перезапуск", out["reason"])

        async with self.S() as s:
            users = (await s.scalars(select(User))).all()
            self.assertGreaterEqual(len(users), 5)
            player = await s.get(User, ids["player"])
            assert player is not None
            self.assertEqual(Decimal(player.balance), Decimal("0"))
            self.assertEqual(player.xp, 0)
            self.assertEqual(player.level, 1)
            self.assertEqual(player.focus_tokens, 0)
            self.assertEqual(player.integrity, 500)
            self.assertIsNone(player.ach_pin)
            admin = await s.get(User, ids["admin"])
            ambassador = await s.get(User, ids["ambassador"])
            owner = await s.get(User, ids["owner"])
            deployer = await s.get(User, ids["deployer"])
            assert admin and ambassador and owner and deployer
            self.assertTrue(admin.is_admin)
            self.assertTrue(ambassador.is_ambassador)
            self.assertTrue(owner.is_owner)
            self.assertTrue(deployer.is_deployer)

            miner = await s.scalar(select(Miner).where(Miner.user_id == ids["player"]))
            assert miner is not None
            self.assertEqual(miner.power, 1)
            self.assertEqual(miner.status, "idle")
            self.assertEqual(Decimal(miner.pending_reward), Decimal("0"))

            async def n(model) -> int:
                return int(await s.scalar(select(func.count()).select_from(model)) or 0)

            self.assertEqual(await n(BalanceHistory), 0)
            self.assertEqual(await n(XpEvent), 0)
            self.assertEqual(await n(DailyCheckIn), 0)
            self.assertEqual(await n(AchievementAward), 0)
            self.assertEqual(await n(IntegrityEvent), 0)
            self.assertEqual(await n(MinerUpgradeLog), 0)
            self.assertEqual(await n(Task), 0)
            self.assertEqual(await n(TaskReport), 0)
            self.assertEqual(await n(PromoCode), 0)
            self.assertEqual(await n(PromoRedemption), 0)
            self.assertEqual(await n(SecretPromoCampaign), 0)
            self.assertEqual(await n(TonDeposit), 0)
            self.assertEqual(await n(WithdrawRequest), 0)
            self.assertEqual(await n(TowerGame), 0)
            self.assertEqual(await n(CityAd), 0)
            self.assertEqual(await n(ClientError), 0)
            self.assertEqual(await n(ReferralReward), 0)
            self.assertEqual(await n(Release), 1)
            bound = (await s.scalars(select(User).where(User.referred_by_id.is_not(None)))).all()
            self.assertEqual(bound, [])
            self.assertGreaterEqual(await n(SupportTicket), 1)
            self.assertGreaterEqual(await n(RoleChange), 1)
            self.assertGreaterEqual(await n(UserWallet), 1)
            self.assertGreaterEqual(await n(ChainCursor), 1)
            self.assertGreaterEqual(await n(CityAdSpot), 1)

            rate = await s.scalar(select(EconomySetting).where(EconomySetting.key == "miner_base_rate"))
            assert rate is not None
            self.assertEqual(json.loads(rate.value_json)["ton_per_hour"], "0.00011111")
            pause = await s.scalar(select(EconomySetting).where(EconomySetting.key == "city_pause"))
            assert pause is not None
            self.assertTrue(json.loads(pause.value_json)["paused"])
            check = await s.scalar(select(EconomySetting).where(EconomySetting.key == "launch_checklist"))
            assert check is not None
            saved = json.loads(check.value_json)
            self.assertTrue(saved["active"])

        pause_api = await self.client.get("/api/v1/city-pause", headers=self._h(DEPLOYER))
        self.assertTrue(pause_api.json()["paused"])
        blocked = await self.client.get("/api/v1/miner", headers=self._h(PLAYER))
        self.assertEqual(blocked.status_code, 503)

        catalog = await self.client.get("/api/v1/economy/settings", headers=self._h(OWNER))
        self.assertEqual(catalog.status_code, 200, catalog.text)
        keys = {row["key"] for row in catalog.json()}
        self.assertNotIn("launch_checklist", keys)

    async def test_checklist_auto_manual_and_close(self):
        await self._ensure(OWNER, is_owner=True)
        await self._ensure(DEPLOYER, is_deployer=True)
        await self._ensure(PLAYER)
        denied = await self.client.get("/api/v1/admin/launch-checklist", headers=self._h(PLAYER))
        self.assertEqual(denied.status_code, 403)

        reset = await self.client.post(
            "/api/v1/admin/city-reset",
            json={"phrase": " СБРОСИТЬ ГОРОД ", "confirmed": True},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(reset.status_code, 200, reset.text)

        view = await self.client.get("/api/v1/admin/launch-checklist", headers=self._h(OWNER))
        self.assertEqual(view.status_code, 200, view.text)
        data = view.json()
        self.assertTrue(data["active"])
        self.assertTrue(data["can_edit"])
        auto_ids = {row["id"] for row in data["auto"]}
        self.assertEqual(auto_ids, {"economy", "miner", "daily", "withdraw", "support_chat", "city_pause"})
        pause_row = next(row for row in data["auto"] if row["id"] == "city_pause")
        self.assertTrue(pause_row["ok"])
        daily_row = next(row for row in data["auto"] if row["id"] == "daily")
        self.assertTrue(daily_row["ok"])
        chat_row = next(row for row in data["auto"] if row["id"] == "support_chat")
        self.assertFalse(chat_row["ok"])
        self.assertNotIn("telegram", json.dumps(data).lower())

        deployer_view = await self.client.get("/api/v1/admin/launch-checklist", headers=self._h(DEPLOYER))
        self.assertEqual(deployer_view.status_code, 200)
        self.assertFalse(deployer_view.json()["can_edit"])

        owner_put_denied = await self.client.put(
            "/api/v1/admin/launch-checklist",
            json={"manual": {"help": True}},
            headers=self._h(DEPLOYER),
        )
        self.assertEqual(owner_put_denied.status_code, 403)

        saved = await self.client.put(
            "/api/v1/admin/launch-checklist",
            json={"manual": {"starter_tasks": True, "promos": True, "help": True, "unpause": False}},
            headers=self._h(OWNER),
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        manual = {row["id"]: row["done"] for row in saved.json()["manual"]}
        self.assertTrue(manual["starter_tasks"])
        self.assertTrue(manual["help"])
        self.assertFalse(manual["unpause"])

        closed = await self.client.post("/api/v1/admin/launch-checklist/close", headers=self._h(OWNER))
        self.assertEqual(closed.status_code, 200, closed.text)
        self.assertFalse(closed.json()["active"])
        again = await self.client.get("/api/v1/admin/launch-checklist", headers=self._h(OWNER))
        self.assertFalse(again.json()["active"])
