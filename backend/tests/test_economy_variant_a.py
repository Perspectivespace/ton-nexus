"""Экономика, вариант A (#206): новые умолчания и миграция 033, которая не трогает свои значения владельца.

Запуск из папки backend: python -m unittest discover -s tests
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import unittest
from decimal import Decimal

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.models import EconomySetting
from app.services.economy_seed import DEFAULTS

D = Decimal

OLD = {
    "miner_base_rate": {"ton_per_hour": "0.00035"},
    "miner_power_mult": {"per_level": "0.08"},
    "miner_capacity_mult": {"per_level": "0.06"},
    "upgrade_base_cost": {"ton": "0.05"},
    "upgrade_cost_scale": {"per_total_levels": "0.01"},
    "upgrade_success_base_bp": {"base": 5500, "min": 1500},
    "soft_caps": {"power": 25, "acceleration": 20, "luck": 20, "capacity": 30, "stability": 25},
    "upgrade_type_weights": {"power": 25, "capacity": 25, "acceleration": 20, "luck": 15, "stability": 15},
    "daily_rewards": {
        "day_1": {"ton": "0.001", "xp": 5},
        "day_2": {"ton": "0.0015", "xp": 8},
        "day_3": {"ton": "0.002", "xp": 10},
        "day_4": {"ton": "0.0025", "xp": 12},
        "day_5": {"ton": "0.003", "xp": 15},
        "day_6": {"ton": "0.0035", "xp": 18},
        "day_7": {"ton": "0.005", "xp": 25, "focus": 1},
    },
}


def _migration():
    path = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "033_economy_variant_a.py"
    spec = importlib.util.spec_from_file_location("mig_033", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Db:
    def __init__(self, values: dict):
        self.engine = sa.create_engine("sqlite://")
        EconomySetting.__table__.create(self.engine)
        with self.engine.begin() as conn:
            for k, v in values.items():
                conn.execute(sa.insert(EconomySetting.__table__).values(key=k, value_json=json.dumps(v)))

    def run(self, fn):
        with self.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            fn()

    def get(self, key):
        with self.engine.connect() as conn:
            row = conn.scalar(sa.text("SELECT value_json FROM economy_settings WHERE key = :k"), {"k": key})
        return None if row is None else json.loads(row)


class NewDefaults(unittest.TestCase):
    def test_variant_a_values(self):
        d = {k: v[0] for k, v in DEFAULTS.items()}
        self.assertEqual(d["miner_base_rate"]["ton_per_hour"], "0.00013889")
        # 0.1 TON в месяц при добыче 24/7 (30 суток)
        self.assertAlmostEqual(float(D(d["miner_base_rate"]["ton_per_hour"]) * 720), 0.1, places=4)
        self.assertEqual(d["miner_power_mult"]["per_level"], "0.30")
        self.assertEqual(d["miner_capacity_mult"]["per_level"], "0.10")
        self.assertEqual(d["upgrade_base_cost"]["ton"], "0.02")
        self.assertEqual(d["upgrade_cost_scale"]["per_total_levels"], "0.015")
        self.assertEqual(d["upgrade_success_base_bp"], {"base": 7500, "min": 1500})
        self.assertEqual((d["soft_caps"]["power"], d["soft_caps"]["capacity"]), (5, 6))
        self.assertEqual((d["soft_caps"]["acceleration"], d["soft_caps"]["luck"], d["soft_caps"]["stability"]), (20, 20, 25))
        w = d["upgrade_type_weights"]
        self.assertEqual(w, {"power": 475, "capacity": 475, "acceleration": 20, "luck": 15, "stability": 15})
        self.assertAlmostEqual((w["power"] + w["capacity"]) / sum(w.values()), 0.95)

    def test_daily_is_thirty_percent_and_xp_unchanged(self):
        new = DEFAULTS["daily_rewards"][0]
        for day, old in OLD["daily_rewards"].items():
            self.assertEqual(D(new[day]["ton"]), D(old["ton"]) * D("0.3"), day)
            self.assertEqual(new[day]["xp"], old["xp"], day)
            self.assertEqual(new[day].get("focus"), old.get("focus"), day)

    def test_migration_targets_match_seed(self):
        mod = _migration()
        self.assertEqual((mod.revision, mod.down_revision), ("033", "032"))
        for key, fields in mod.GROUPS:
            for path, old, new in fields:
                cur = DEFAULTS[key][0]
                for p in path:
                    cur = cur[p]
                self.assertEqual(D(str(cur)), D(str(new)), (key, path))
                prev = OLD[key]
                for p in path:
                    prev = prev[p]
                self.assertEqual(D(str(prev)), D(str(old)), (key, path))


class Migration(unittest.TestCase):
    def setUp(self):
        self.mod = _migration()
        self.new = {k: json.loads(json.dumps(v[0])) for k, v in DEFAULTS.items() if k in OLD}

    def test_old_defaults_become_new(self):
        db = Db(json.loads(json.dumps(OLD)))
        db.run(self.mod.upgrade)
        for key, want in self.new.items():
            got = db.get(key)
            self.assertEqual(got, want, key)
        # поля вне миграции целы: xp и focus ежедневок, минимум шанса, остальные потолки
        self.assertEqual(db.get("daily_rewards")["day_7"]["focus"], 1)
        self.assertEqual(db.get("upgrade_success_base_bp")["min"], 1500)
        db.run(self.mod.upgrade)  # повтор ничего не меняет
        for key, want in self.new.items():
            self.assertEqual(db.get(key), want, key)

    def test_owner_values_are_kept(self):
        custom = json.loads(json.dumps(OLD))
        custom["miner_base_rate"]["ton_per_hour"] = "0.0004"
        custom["upgrade_base_cost"]["ton"] = "0.07"
        custom["soft_caps"]["power"] = 30  # свой потолок Мощности; потолок Ёмкости — по умолчанию
        custom["upgrade_type_weights"]["luck"] = 40
        custom["daily_rewards"]["day_3"]["ton"] = "0.0021"
        custom["upgrade_success_base_bp"]["base"] = 6000
        db = Db(custom)
        db.run(self.mod.upgrade)
        self.assertEqual(db.get("miner_base_rate"), {"ton_per_hour": "0.0004"})
        self.assertEqual(db.get("upgrade_base_cost"), {"ton": "0.07"})
        self.assertEqual(db.get("soft_caps")["power"], 30)
        self.assertEqual(db.get("soft_caps")["capacity"], 6)  # неизменённый потолок обновился
        self.assertEqual(db.get("upgrade_type_weights"), custom["upgrade_type_weights"])  # группа цела
        self.assertEqual(db.get("daily_rewards"), custom["daily_rewards"])  # группа цела
        self.assertEqual(db.get("upgrade_success_base_bp"), {"base": 6000, "min": 1500})
        # остальные, не тронутые владельцем, обновились
        self.assertEqual(db.get("miner_power_mult"), {"per_level": "0.30"})
        self.assertEqual(db.get("upgrade_cost_scale"), {"per_total_levels": "0.015"})

    def test_numeric_spelling_is_equal(self):
        v = {"miner_base_rate": {"ton_per_hour": "0.000350"}, "upgrade_base_cost": {"ton": 0.05}}
        db = Db(v)
        db.run(self.mod.upgrade)
        self.assertEqual(db.get("miner_base_rate"), {"ton_per_hour": "0.00013889"})
        self.assertEqual(db.get("upgrade_base_cost"), {"ton": "0.02"})

    def test_missing_rows_and_broken_json_are_skipped(self):
        db = Db({"other": {"x": 1}})
        with db.engine.begin() as conn:
            conn.execute(sa.insert(EconomySetting.__table__).values(key="soft_caps", value_json="{oops"))
            conn.execute(sa.insert(EconomySetting.__table__).values(key="daily_rewards", value_json='{"day_1": {"ton": "0.001"}}'))
        db.run(self.mod.upgrade)
        self.assertEqual(db.get("other"), {"x": 1})
        self.assertIsNone(db.get("miner_base_rate"))
        with db.engine.connect() as conn:
            self.assertEqual(conn.scalar(sa.text("SELECT value_json FROM economy_settings WHERE key='soft_caps'")), "{oops")
        self.assertEqual(db.get("daily_rewards"), {"day_1": {"ton": "0.001"}})  # неполная запись не трогается

    def test_downgrade_restores_only_untouched_new_values(self):
        db = Db(json.loads(json.dumps(OLD)))
        db.run(self.mod.upgrade)
        with db.engine.begin() as conn:
            conn.execute(
                sa.text("UPDATE economy_settings SET value_json = :v WHERE key = 'miner_power_mult'"),
                {"v": json.dumps({"per_level": "0.25"})},
            )
        db.run(self.mod.downgrade)
        self.assertEqual(db.get("miner_power_mult"), {"per_level": "0.25"})  # своё значение цело
        for key in OLD:
            if key != "miner_power_mult":
                self.assertEqual(db.get(key), OLD[key], key)


if __name__ == "__main__":
    unittest.main()
