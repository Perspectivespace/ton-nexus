"""Достижения под вариант A (#208): новые умолчания, миграция 034, нет повторной награды за новые пороги.

Запуск из папки backend: python -m unittest tests.test_achievements_variant_a
"""

from __future__ import annotations

import copy
import importlib.util
import itertools
import json
import pathlib
import unittest
import warnings
from datetime import datetime, timezone
from decimal import Decimal

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AchievementAward, EconomySetting, Miner, User
from app.services import achievement_rules as rules
from app.services import achievements as svc
from app.services.economy_seed import DEFAULTS

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")
D = Decimal
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
_TG = itertools.count(93000)


def _migration():
    path = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "034_achievements_variant_a.py"
    spec = importlib.util.spec_from_file_location("mig_034", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tiers(cfg, branch):
    return [(t["at"], D(t["ton"]), t["xp"]) for t in cfg["branches"][branch]["tiers"]]


def _setting(tiers_by_branch: dict, **extra) -> dict:
    v = copy.deepcopy(rules.DEFAULT)
    for name, tiers in tiers_by_branch.items():
        v["branches"][name]["tiers"] = [{"at": at, "ton": ton, "xp": xp, "enabled": True} for at, ton, xp in tiers]
    v.update(extra)
    return v


MOD = _migration()
OLD = {k: v[0] for k, v in MOD.BRANCHES.items()}
NEW = {k: v[1] for k, v in MOD.BRANCHES.items()}


class NewDefaults(unittest.TestCase):
    def test_values(self):
        d = rules.normalize(rules.defaults())
        self.assertEqual([t[0] for t in _tiers(d, "miner")], [5, 8, 14, 22, 35, 55, 76])
        self.assertEqual([t[1] for t in _tiers(d, "miner")], [D(x) for x in ("0", "0", "0.02", "0.05", "0.1", "0.2", "0.4")])
        self.assertEqual([t[1] for t in _tiers(d, "tasks")][-1], D("1"))
        self.assertEqual([t[1] for t in _tiers(d, "games")][-1], D("1"))
        self.assertEqual([t[1] for t in _tiers(d, "level")][-1], D("2"))
        # первые ступени заданий, игр, уровня аккаунта и две первые майнера — только значок
        for branch, n in (("tasks", 1), ("games", 2), ("level", 1), ("miner", 2)):
            self.assertTrue(all(t[1] == 0 for t in _tiers(d, branch)[:n]), branch)
            self.assertGreater(_tiers(d, branch)[n][1], 0, branch)
        # 42 ступени, максимум за ступень 2 TON, пул всех ступеней 11.51 TON
        self.assertEqual(sum(len(b["tiers"]) for b in d["branches"].values()), 42)
        all_ton = [t[1] for b in rules.BRANCHES for t in _tiers(d, b)]
        self.assertEqual(max(all_ton), D("2"))
        self.assertEqual(sum(all_ton), D("11.51"))
        # порог ручного подтверждения не менялся; амбассадор — как был
        self.assertEqual(d["manual_from_ton"], "10")
        self.assertEqual([t[0] for t in _tiers(d, "ambassador")], [1, 10, 50, 100, 300])

    def test_miner_top_tier_is_reachable_with_seed_caps(self):
        caps = DEFAULTS["soft_caps"][0]
        self.assertEqual(sum(caps.values()), 76)
        self.assertEqual(rules.defaults()["branches"]["miner"]["tiers"][-1]["at"], sum(caps.values()))

    def test_migration_new_equals_seed_and_xp_unchanged(self):
        self.assertEqual((MOD.revision, MOD.down_revision), ("034", "033"))
        d = rules.defaults()
        for name in MOD.BRANCHES:
            self.assertEqual(_tiers(d, name), [(at, D(ton), xp) for at, ton, xp in NEW[name]], name)
            self.assertEqual([t[2] for t in OLD[name]], [t[2] for t in NEW[name]], name)
        self.assertEqual(OLD["tasks"][-1][:2], (5000, "20"))
        self.assertEqual([t[0] for t in OLD["miner"]], [5, 10, 25, 50, 75, 100, 120])


class Db:
    def __init__(self, value):
        self.engine = sa.create_engine("sqlite://")
        EconomySetting.__table__.create(self.engine)
        if value is not None:
            raw = value if isinstance(value, str) else json.dumps(value)
            with self.engine.begin() as conn:
                conn.execute(sa.insert(EconomySetting.__table__).values(key=rules.KEY, value_json=raw))

    def run(self, fn):
        with self.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            fn()

    def raw(self):
        with self.engine.connect() as conn:
            return conn.scalar(sa.text("SELECT value_json FROM economy_settings WHERE key = :k"), {"k": rules.KEY})

    def get(self):
        r = self.raw()
        return None if r is None else json.loads(r)


class Migration(unittest.TestCase):
    def test_old_defaults_become_new_and_other_fields_kept(self):
        v = _setting(OLD, manual_from_ton="10", retroactive=False, start_at=NOW.isoformat())
        v["branches"]["games"]["enabled"] = False
        db = Db(v)
        db.run(MOD.upgrade)
        got = db.get()
        for name in NEW:
            self.assertEqual(_tiers(got, name), [(at, D(ton), xp) for at, ton, xp in NEW[name]], name)
        self.assertEqual(got["manual_from_ton"], "10")
        self.assertFalse(got["retroactive"])
        self.assertEqual(got["start_at"], NOW.isoformat())
        self.assertFalse(got["branches"]["games"]["enabled"])  # вкл/выкл ветки не трогаем
        self.assertEqual(got["branches"]["ambassador"], v["branches"]["ambassador"])
        self.assertEqual(rules.merged(got)["branches"]["miner"]["tiers"][-1]["at"], 76)  # проходит проверку настройки
        before = db.raw()
        db.run(MOD.upgrade)  # повтор ничего не меняет
        self.assertEqual(db.raw(), before)

    def test_owner_changed_branch_is_kept(self):
        v = _setting(OLD)
        v["branches"]["tasks"]["tiers"][3]["ton"] = "0.25"  # своя сумма
        v["branches"]["level"]["tiers"][-1]["enabled"] = False  # выключенная ступень — тоже своё
        v["branches"]["miner"]["tiers"].pop()  # убрал ступень 120
        db = Db(v)
        db.run(MOD.upgrade)
        got = db.get()
        self.assertEqual(got["branches"]["tasks"], v["branches"]["tasks"])
        self.assertEqual(got["branches"]["level"], v["branches"]["level"])
        self.assertEqual(got["branches"]["miner"], v["branches"]["miner"])
        self.assertEqual(_tiers(got, "games"), [(at, D(ton), xp) for at, ton, xp in NEW["games"]])  # нетронутая обновилась

    def test_numeric_spelling_and_order_are_equal(self):
        v = _setting(OLD)
        v["branches"]["tasks"]["tiers"][0]["ton"] = "0.030"
        v["branches"]["tasks"]["tiers"][1]["ton"] = 0.06
        v["branches"]["miner"]["tiers"].reverse()
        db = Db(v)
        db.run(MOD.upgrade)
        got = db.get()
        self.assertEqual(_tiers(got, "tasks")[0], (10, D("0"), 10))
        self.assertEqual(_tiers(got, "miner")[1], (8, D("0"), 20))

    def test_missing_row_broken_json_and_missing_branch_are_skipped(self):
        db = Db(None)
        db.run(MOD.upgrade)
        self.assertIsNone(db.raw())
        db = Db("{oops")
        db.run(MOD.upgrade)
        self.assertEqual(db.raw(), "{oops")
        v = _setting(OLD)
        del v["branches"]["miner"]
        v["branches"]["games"] = "bad"
        db = Db(v)
        db.run(MOD.upgrade)
        got = db.get()
        self.assertNotIn("miner", got["branches"])
        self.assertEqual(got["branches"]["games"], "bad")
        self.assertEqual(_tiers(got, "tasks")[-1], (5000, D("1"), 90))

    def test_downgrade_restores_only_untouched_new_values(self):
        db = Db(_setting(OLD))
        db.run(MOD.upgrade)
        v = db.get()
        v["branches"]["miner"]["tiers"][-1]["ton"] = "0.5"  # владелец поправил после миграции
        with db.engine.begin() as conn:
            conn.execute(sa.text("UPDATE economy_settings SET value_json = :v"), {"v": json.dumps(v)})
        db.run(MOD.downgrade)
        got = db.get()
        self.assertEqual(got["branches"]["miner"], v["branches"]["miner"])  # своё цело
        for name in ("tasks", "games", "level"):
            self.assertEqual(_tiers(got, name), [(at, D(ton), xp) for at, ton, xp in OLD[name]], name)


class NoDoublePayout(unittest.IsolatedAsyncioTestCase):
    """После смены порогов майнера (10/25/50/… → 8/14/22/…) за уже пройденный путь второй раз не платим."""

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    async def player(self, s, levels: tuple[int, int, int, int, int], old_tiers=(), status="paid") -> User:
        u = User(telegram_id=next(_TG), balance=D("0"))
        s.add(u)
        await s.flush()
        p, c, a, lk, st = levels
        s.add(Miner(user_id=u.id, power=p, capacity=c, acceleration=a, luck=lk, stability=st))
        for t in old_tiers:  # ступени, выданные по старым порогам
            s.add(AchievementAward(user_id=u.id, branch="miner", tier=t, ton=D("0"), xp=0, status=status, created_at=NOW))
        await s.flush()
        return u

    async def miner_rows(self, s, u):
        rows = (await s.scalars(select(AchievementAward).where(AchievementAward.user_id == u.id, AchievementAward.branch == "miner"))).all()
        return {a.tier: (a.status, D(a.ton).normalize(), a.xp) for a in rows}

    async def test_holder_of_old_tier_25_gets_lower_new_tiers_without_reward(self):
        async with self.S() as s:
            u = await self.player(s, (5, 6, 10, 5, 4), old_tiers=(5, 10, 25))  # сумма 30
            new = await svc.check(s, u, now=NOW)
            await s.commit()
            self.assertEqual([a for a in new if a.branch == "miner"], [])  # ни праздника, ни выплаты
            rows = await self.miner_rows(s, u)
            for t in (8, 14, 22):
                self.assertEqual(rows[t], ("baseline", D("0"), 0), t)
            self.assertNotIn(35, rows)
            self.assertEqual(D((await s.get(User, u.id)).balance), 0)
            self.assertEqual(await svc.check(s, u, now=NOW), [])  # повтор ничего не делает

    async def test_progress_beyond_old_tier_is_paid(self):
        async with self.S() as s:
            u = await self.player(s, (5, 6, 2, 1, 1), old_tiers=(5, 10))  # сумма 15
            new = await svc.check(s, u, now=NOW)
            await s.commit()
            self.assertEqual([(a.tier, a.status, D(a.ton).normalize()) for a in new if a.branch == "miner"], [(14, "paid", D("0.02"))])
            rows = await self.miner_rows(s, u)
            self.assertEqual(rows[8], ("baseline", D("0"), 0))
            self.assertEqual(D((await s.get(User, u.id)).balance), D("0.02"))

    async def test_rejected_or_top_old_tier_also_counts(self):
        async with self.S() as s:
            u = await self.player(s, (25, 30, 20, 20, 25), old_tiers=(5, 10, 25, 50, 75, 100, 120))  # сумма 120
            r = await self.player(s, (3, 3, 2, 1, 1), old_tiers=(10,), status="rejected")  # сумма 10
            new = await svc.check(s, u, now=NOW) + await svc.check(s, r, now=NOW)
            await s.commit()
            self.assertEqual([a for a in new if a.branch == "miner"], [])
            self.assertEqual({t for t, v in (await self.miner_rows(s, u)).items() if v[0] == "baseline"}, {8, 14, 22, 35, 55, 76})
            self.assertEqual((await self.miner_rows(s, r))[8], ("baseline", D("0"), 0))

    async def test_new_player_gets_badge_only_tiers_then_paid(self):
        async with self.S() as s:
            u = await self.player(s, (5, 6, 3, 1, 1))  # сумма 16
            new = await svc.check(s, u, now=NOW)
            await s.commit()
            self.assertEqual(sorted((a.tier, a.status, D(a.ton).normalize(), a.xp) for a in new if a.branch == "miner"),
                             [(5, "paid", D("0"), 10), (8, "paid", D("0"), 20), (14, "paid", D("0.02"), 30)])

    async def test_counts_and_wall_use_current_tiers_only(self):
        async with self.S() as s:
            u = await self.player(s, (5, 6, 10, 5, 4), old_tiers=(5, 10, 25))
            await svc.check(s, u, now=NOW)
            await s.commit()
            view = await svc.player_view(s, u)
            miner = next(b for b in view["branches"] if b["key"] == "miner")
            self.assertEqual([t["at"] for t in miner["tiers"] if t["done"]], [5, 8, 14, 22])
            self.assertEqual(view["done"], 4)  # старые 10 и 25 не считаются вторым разом
            self.assertEqual(view["total"], 42)  # как и раньше: все включённые ступени настройки
            wall = await svc.wall(s, user_id=u.id)
            self.assertEqual(wall["entries"][0]["count"], 4)


if __name__ == "__main__":
    unittest.main()
