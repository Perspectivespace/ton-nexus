"""Экономика, вариант A: новые значения по умолчанию у майнера, усиления и ежедневок

Revision ID: 033
Revises: 032
Create Date: 2026-12-10

Меняются только настройки в economy_settings (JSON в тексте), и только там, где значение ещё равно
старому умолчанию. Если владелец уже задал своё, группа полей не трогается (нет строки настройки —
ничего не делается: её засеет seed_economy уже с новым значением). Уже начисленные балансы не меняются:
затронуты только будущие начисления. Откат возвращает старое умолчание только там, где стоит новое.

Группы (поля группы меняются только все вместе):
- miner_base_rate: ton_per_hour 0.00035 -> 0.00013889 (0.252 -> 0.1 TON в месяц при добыче 24/7)
- miner_power_mult.per_level 0.08 -> 0.30; miner_capacity_mult.per_level 0.06 -> 0.10
- upgrade_base_cost.ton 0.05 -> 0.02; upgrade_cost_scale.per_total_levels 0.01 -> 0.015
- upgrade_success_base_bp.base 5500 -> 7500 (min не трогаем)
- soft_caps: power 25 -> 5 и capacity 30 -> 6 (каждый — своя группа; остальные потолки не трогаем)
- upgrade_type_weights: 25/25/20/15/15 -> 475/475/20/15/15 (все пять весов вместе, чтобы не сломать пропорции)
- daily_rewards: ton за все 7 дней — 30% от прежних (xp и focus не трогаем)
"""

import json
from decimal import Decimal, InvalidOperation

from alembic import op
import sqlalchemy as sa

revision = "033"
down_revision = "032"
branch_labels = None
depends_on = None

# (ключ настройки, [(путь внутри JSON, старое, новое), ...]); группа меняется, только если ВСЕ поля равны старому
GROUPS = [
    ("miner_base_rate", [(("ton_per_hour",), "0.00035", "0.00013889")]),
    ("miner_power_mult", [(("per_level",), "0.08", "0.30")]),
    ("miner_capacity_mult", [(("per_level",), "0.06", "0.10")]),
    ("upgrade_base_cost", [(("ton",), "0.05", "0.02")]),
    ("upgrade_cost_scale", [(("per_total_levels",), "0.01", "0.015")]),
    ("upgrade_success_base_bp", [(("base",), 5500, 7500)]),
    ("soft_caps", [(("power",), 25, 5)]),
    ("soft_caps", [(("capacity",), 30, 6)]),
    (
        "upgrade_type_weights",
        [
            (("power",), 25, 475),
            (("capacity",), 25, 475),
            (("acceleration",), 20, 20),
            (("luck",), 15, 15),
            (("stability",), 15, 15),
        ],
    ),
    (
        "daily_rewards",
        [
            ((f"day_{d}", "ton"), old, new)
            for d, (old, new) in enumerate(
                [
                    ("0.001", "0.0003"),
                    ("0.0015", "0.00045"),
                    ("0.002", "0.0006"),
                    ("0.0025", "0.00075"),
                    ("0.003", "0.0009"),
                    ("0.0035", "0.00105"),
                    ("0.005", "0.0015"),
                ],
                start=1,
            )
        ],
    ),
]


def _same(a, b) -> bool:
    """Число или строка-число сравниваются как числа; bool и прочее — как есть."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except (InvalidOperation, ValueError):
        return False


def _get(value, path):
    for p in path:
        if not isinstance(value, dict) or p not in value:
            return None, False
        value = value[p]
    return value, True


def _set(value, path, new) -> None:
    for p in path[:-1]:
        value = value[p]
    value[path[-1]] = new


def _swap(forward: bool) -> None:
    bind = op.get_bind()
    for key, fields in GROUPS:
        row = bind.execute(sa.text("SELECT value_json FROM economy_settings WHERE key = :k"), {"k": key}).first()
        if row is None:
            continue
        try:
            value = json.loads(row[0])
        except (TypeError, ValueError):
            continue  # испорченное значение не чиним миграцией — его покажет и поправит владелец
        if not isinstance(value, dict):
            continue
        ok = True
        for path, old, new in fields:
            cur, found = _get(value, path)
            src = old if forward else new
            if not found or not _same(cur, src):
                ok = False
                break
        if not ok:
            continue
        changed = False
        for path, old, new in fields:
            dst = new if forward else old
            cur, _ = _get(value, path)
            if not _same(cur, dst) or type(cur) is not type(dst):
                _set(value, path, dst)
                changed = True
        if changed:
            bind.execute(
                sa.text("UPDATE economy_settings SET value_json = :v WHERE key = :k"),
                {"v": json.dumps(value, ensure_ascii=False), "k": key},
            )


def upgrade() -> None:
    _swap(True)


def downgrade() -> None:
    _swap(False)
