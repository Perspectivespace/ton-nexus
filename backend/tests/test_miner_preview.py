"""Предпросмотр усиления: те же формулы, что добыча и попытка; запрос ничего не списывает.

Запуск из папки backend: python -m pytest -q tests/test_miner_preview.py
"""

from __future__ import annotations

import itertools
import unittest
import warnings
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.miner import Miner
from app.models.user import User
from app.services import miner as miner_svc
from app.services import miner_preview as preview_svc
from app.services import upgrade as upgrade_svc
from app.services.economy_seed import DEFAULTS
from app.services.upgrade_cost import upgrade_cost

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

D = Decimal
_TG = itertools.count(28001)
RATE = D(DEFAULTS["miner_base_rate"][0]["ton_per_hour"])
P_MULT = D(DEFAULTS["miner_power_mult"][0]["per_level"])
C_MULT = D(DEFAULTS["miner_capacity_mult"][0]["per_level"])
HOURS = float(DEFAULTS["miner_session_hours"][0]["hours"])
LUCK_CFG = DEFAULTS["miner_luck_roll_bp"][0]
DECAY = int(DEFAULTS["upgrade_success_decay_per_level_bp"][0]["decay"])
CAPS = DEFAULTS["soft_caps"][0]


async def _env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def _player(s, *, miner_kw=None, **user_kw):
    u = User(telegram_id=next(_TG), balance=D("10"), **user_kw)
    s.add(u)
    await s.flush()
    m = Miner(user_id=u.id, **(miner_kw or {}))
    s.add(m)
    await s.flush()
    return u, m


def _stat(preview, key):
    return next(s for s in preview.stats if s.key == key)


class HelperMatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_effects_and_success_match_real_functions(self):
        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(
                s,
                miner_kw={"power": 2, "capacity": 3, "acceleration": 4, "luck": 5, "stability": 6},
                success_boost_bp=500,
            )
            preview = await preview_svc.get_upgrade_preview(s, u)
            self.assertEqual(preview.upgrade_cost, await upgrade_cost(s, m))
            self.assertEqual(preview.success_boost_bp, 500)

            power = _stat(preview, "power")
            self.assertEqual(power.effect["ton_per_hour"], miner_svc.ton_per_hour_at(2, RATE, P_MULT))
            self.assertEqual(power.next_effect["ton_per_hour"], miner_svc.ton_per_hour_at(3, RATE, P_MULT))
            self.assertEqual(power.effect["ton_per_hour"], miner_svc._ton_per_hour(m, RATE, P_MULT))

            cap = _stat(preview, "capacity")
            self.assertEqual(cap.effect["multiplier"], miner_svc.cap_factor_at(3, C_MULT))
            self.assertEqual(
                cap.effect["ton_per_cycle"],
                miner_svc.storage_cap_at(
                    power=2, capacity=3, acceleration=4,
                    base_rate=RATE, power_mult=P_MULT, capacity_mult=C_MULT, base_hours=HOURS,
                ),
            )
            self.assertEqual(cap.next_effect["multiplier"], miner_svc.cap_factor_at(4, C_MULT))

            acc = _stat(preview, "acceleration")
            self.assertEqual(acc.effect["cycle_hours"], miner_svc.cycle_hours_at(4, HOURS))
            self.assertEqual(acc.next_effect["cycle_hours"], miner_svc.cycle_hours_at(5, HOURS))
            self.assertEqual(acc.effect["cycle_hours"], miner_svc._cycle_hours(m, HOURS))

            luck = _stat(preview, "luck")
            self.assertEqual(tuple(luck.effect[k] for k in ("min_bp", "max_bp")), miner_svc.luck_range_bp(5, LUCK_CFG))
            self.assertEqual(
                tuple(luck.next_effect[k] for k in ("min_bp", "max_bp")),
                miner_svc.luck_range_bp(6, LUCK_CFG),
            )

            stab = _stat(preview, "stability")
            self.assertEqual(stab.effect["relief_bp"], upgrade_svc.stability_relief_bp(6, DECAY, CAPS["stability"]))
            self.assertEqual(stab.effect["effect_ceiling_level"], CAPS["stability"])
            self.assertEqual(stab.next_effect["relief_bp"], upgrade_svc.stability_relief_bp(7, DECAY, CAPS["stability"]))

            for row in preview.stats:
                self.assertEqual(row.success_chance_bp, await upgrade_svc.preview_success_bp(s, m, row.key, u))
                self.assertEqual(row.cap, CAPS[row.key])
        await engine.dispose()

    async def test_stability_relief_grows_to_cap(self):
        cap = CAPS["stability"]
        self.assertEqual(upgrade_svc.stability_relief_bp(1, DECAY, cap), 0)
        self.assertEqual(upgrade_svc.stability_relief_bp(cap, DECAY, cap), DECAY // 2)
        prev = -1
        for level in range(1, cap + 1):
            relief = upgrade_svc.stability_relief_bp(level, DECAY, cap)
            self.assertGreater(relief, prev)
            prev = relief
        self.assertEqual(upgrade_svc.stability_relief_bp(5, DECAY, 1), 0)

        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(s, miner_kw={"power": 5, "stability": 11})
            preview = await preview_svc.get_upgrade_preview(s, u)
            stab = _stat(preview, "stability")
            self.assertGreater(stab.next_effect["relief_bp"], stab.effect["relief_bp"])
            self.assertEqual(stab.effect["effect_ceiling_level"], cap)
            self.assertEqual(
                await upgrade_svc.preview_success_bp(s, m, "power", u),
                _stat(preview, "power").success_chance_bp,
            )
            m.stability = cap
            await s.flush()
            later = await preview_svc.get_upgrade_preview(s, u)
            self.assertGreater(_stat(later, "stability").effect["relief_bp"], stab.effect["relief_bp"])
            self.assertEqual(_stat(later, "stability").effect["relief_bp"], DECAY // 2)
        await engine.dispose()


class DropChanceTest(unittest.IsolatedAsyncioTestCase):
    async def test_default_weights_sum_to_100_percent(self):
        engine, Session = await _env()
        async with Session() as s:
            u, _ = await _player(s)
            preview = await preview_svc.get_upgrade_preview(s, u)
            self.assertEqual(sum(row.drop_chance_bp for row in preview.stats), 10000)
            by_key = {row.key: row.drop_chance_bp for row in preview.stats}
            self.assertEqual(by_key["power"], 4750)
            self.assertEqual(by_key["capacity"], 4750)
            self.assertEqual(by_key["acceleration"], 200)
            self.assertEqual(by_key["luck"], 150)
            self.assertEqual(by_key["stability"], 150)
        await engine.dispose()

    async def test_focus_and_ban_change_drop_chances(self):
        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(s, focus_tokens=1, block_tokens=1)
            base = await preview_svc.get_upgrade_preview(s, u)
            focused = await preview_svc.get_upgrade_preview(s, u, use_focus_on="luck")
            banned = await preview_svc.get_upgrade_preview(s, u, block_type="power")
            self.assertGreater(_stat(focused, "luck").drop_chance_bp, _stat(base, "luck").drop_chance_bp)
            self.assertEqual(_stat(banned, "power").drop_chance_bp, 0)
            self.assertGreater(_stat(banned, "capacity").drop_chance_bp, _stat(base, "capacity").drop_chance_bp)
            self.assertEqual(sum(row.drop_chance_bp for row in focused.stats), 10000)
            self.assertEqual(sum(row.drop_chance_bp for row in banned.stats), 10000)

            weights = await upgrade_svc.resolve_upgrade_weights(s, m, use_focus_on="luck")
            self.assertEqual(
                {row.key: row.drop_chance_bp for row in focused.stats},
                upgrade_svc.drop_chance_bp(weights),
            )
        await engine.dispose()

    async def test_capped_stat_has_zero_drop_chance(self):
        engine, Session = await _env()
        async with Session() as s:
            u, _ = await _player(s, miner_kw={"power": CAPS["power"]})
            preview = await preview_svc.get_upgrade_preview(s, u)
            power = _stat(preview, "power")
            self.assertTrue(power.at_cap)
            self.assertEqual(power.drop_chance_bp, 0)
            self.assertIsNone(power.next_effect)
            self.assertEqual(sum(row.drop_chance_bp for row in preview.stats), 10000)
            self.assertGreater(_stat(preview, "capacity").drop_chance_bp, 0)
        await engine.dispose()

    async def test_expected_success_is_weighted_average(self):
        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(s, miner_kw={"power": 3, "capacity": 2, "stability": 4}, success_boost_bp=1000)
            preview = await preview_svc.get_upgrade_preview(s, u)
            weights = await upgrade_svc.resolve_upgrade_weights(s, m)
            success = {row.key: row.success_chance_bp for row in preview.stats}
            self.assertEqual(preview.expected_success_bp, preview_svc.expected_success_bp(weights, success))
        await engine.dispose()

    async def test_preview_success_matches_attempt(self):
        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(s, miner_kw={"power": 5, "stability": 11})
            preview = await preview_svc.get_upgrade_preview(s, u)
            want = _stat(preview, "power").success_chance_bp
            with mock.patch.object(upgrade_svc, "_weighted_choice", return_value="power"):
                with mock.patch.object(upgrade_svc.random, "randint", return_value=1):
                    result = await upgrade_svc.attempt_upgrade(s, user_id=u.id)
            self.assertEqual(result.upgrade_type, "power")
            self.assertEqual(result.success_chance_bp, want)
        await engine.dispose()


class ReadOnlyTest(unittest.IsolatedAsyncioTestCase):
    async def test_preview_does_not_spend_balance_or_tokens(self):
        engine, Session = await _env()
        async with Session() as s:
            u, m = await _player(
                s,
                miner_kw={"status": "running"},
                focus_tokens=2,
                block_tokens=3,
                success_boost_bp=500,
            )
            before = (D(u.balance), u.focus_tokens, u.block_tokens, u.success_boost_bp, m.status, m.power)
            await preview_svc.get_upgrade_preview(s, u, use_focus_on="capacity", block_type="power")
            await s.refresh(u)
            await s.refresh(m)
            self.assertEqual(
                (D(u.balance), u.focus_tokens, u.block_tokens, u.success_boost_bp, m.status, m.power),
                before,
            )
        await engine.dispose()


class PreviewApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.core.config import settings
        from app.db.session import get_db
        from app.main import app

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
        self._debug = mock.patch.object(settings, "debug", True)
        self._debug.start()
        self.addCleanup(self._debug.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        self.addAsyncCleanup(self.client.aclose)

    async def _user(self, **kw) -> tuple[int, int]:
        tg = next(_TG)
        async with self.S() as s:
            u = User(telegram_id=tg, username="miner", balance=D("10"), **kw)
            s.add(u)
            await s.flush()
            s.add(Miner(user_id=u.id, power=2, capacity=2, luck=3, stability=4))
            await s.commit()
            await s.refresh(u)
            return tg, u.id

    @staticmethod
    def h(tg: int) -> dict:
        return {"X-Telegram-Init-Data": f"dev:{tg}"}

    async def test_preview_endpoint_is_read_only(self):
        tg, uid = await self._user(focus_tokens=1, block_tokens=1, success_boost_bp=500)
        r = await self.client.get(
            "/api/v1/miner/upgrade-preview",
            params={"use_focus_on": "luck", "block_type": "power"},
            headers=self.h(tg),
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(set(data), {
            "upgrade_cost", "focus_tokens", "block_tokens", "success_boost_bp",
            "expected_success_bp", "stats",
        })
        self.assertEqual(len(data["stats"]), 5)
        self.assertEqual(sum(row["drop_chance_bp"] for row in data["stats"]), 10000)
        self.assertEqual(data["focus_tokens"], 1)
        self.assertEqual(data["block_tokens"], 1)
        self.assertEqual(data["success_boost_bp"], 500)
        power = next(row for row in data["stats"] if row["key"] == "power")
        self.assertEqual(power["drop_chance_bp"], 0)
        self.assertIn("ton_per_hour", power["effect"])
        luck = next(row for row in data["stats"] if row["key"] == "luck")
        self.assertIn("min_bp", luck["effect"])
        stab = next(row for row in data["stats"] if row["key"] == "stability")
        self.assertEqual(stab["effect"]["effect_ceiling_level"], 25)

        async with self.S() as s:
            user = await s.get(User, uid)
            miner = await s.scalar(select(Miner).where(Miner.user_id == uid))
            self.assertEqual(D(user.balance), D("10"))
            self.assertEqual(user.focus_tokens, 1)
            self.assertEqual(user.block_tokens, 1)
            self.assertEqual(user.success_boost_bp, 500)
            self.assertEqual(miner.power, 2)

    async def test_invalid_focus_is_400(self):
        tg, _ = await self._user()
        r = await self.client.get(
            "/api/v1/miner/upgrade-preview",
            params={"use_focus_on": "nope"},
            headers=self.h(tg),
        )
        self.assertEqual(r.status_code, 400)

    async def test_preview_requires_auth(self):
        from app.core.config import settings

        with mock.patch.object(settings, "debug", False):
            r = await self.client.get("/api/v1/miner/upgrade-preview")
        self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
