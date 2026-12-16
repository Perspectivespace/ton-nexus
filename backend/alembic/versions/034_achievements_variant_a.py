"""Достижения под экономику варианта A: новые суммы и ступени «Уровня майнера»

Revision ID: 034
Revises: 033
Create Date: 2026-12-10

Меняется только настройка economy_settings «achievements» (JSON в тексте), и только ветки, у которых
список ступеней ещё в точности равен старому умолчанию (порог, TON, XP, ступень включена; TON сравнивается
как число). Если владелец поменял в ветке хоть одну ступень, ветка не трогается. Нет строки, битый JSON,
нет ветки — ничего не делается (новые установки сеют уже новые умолчания). Остальные поля настройки
(вкл/выкл веток и всей системы, порог ручного подтверждения 10 TON, «засчитывать прошлое») не меняются.
Уже выданные ступени и выплаченные суммы не меняются.

Ветки:
- tasks: пороги те же, TON 0 / 0.01 / 0.03 / 0.05 / 0.1 / 0.2 / 0.3 / 0.5 / 1 (было до 20);
- miner: пороги 5 / 8 / 14 / 22 / 35 / 55 / 76 (было 5 / 10 / 25 / 50 / 75 / 100 / 120; максимум суммы статов
  при потолках 5 / 6 / 20 / 20 / 25 — 76), TON 0 / 0 / 0.02 / 0.05 / 0.1 / 0.2 / 0.4;
- games: пороги те же, TON 0 / 0 / 0.01 / 0.02 / 0.05 / 0.1 / 0.2 / 0.3 / 0.5 / 1 (было до 10);
- level: пороги те же, TON 0 / 0.02 / 0.05 / 0.1 / 0.2 / 0.3 / 0.5 / 0.7 / 1 / 1.5 / 2 (было до 20).
XP ступеней прежние (10 × номер ступени). Амбассадор не меняется.

Повторной выплаты за новые пороги майнера нет: services/achievements.check записывает ступень как пройденную
без награды (baseline), если у игрока в этой ветке уже есть ступень с бóльшим порогом.
Откат симметричный: старое умолчание возвращается только там, где ветка равна новому.
"""

import json
from decimal import Decimal, InvalidOperation

from alembic import op
import sqlalchemy as sa

revision = "034"
down_revision = "033"
branch_labels = None
depends_on = None

KEY = "achievements"


def _tiers(pairs):
    return [(at, ton, 10 * (i + 1)) for i, (at, ton) in enumerate(pairs)]


# ветка → (старые ступени, новые ступени); ступень = (порог, TON, XP)
BRANCHES = {
    "tasks": (
        _tiers([(10, "0.03"), (25, "0.06"), (50, "0.1"), (100, "0.2"), (250, "0.5"),
                (500, "1"), (1000, "5"), (2500, "10"), (5000, "20")]),
        _tiers([(10, "0"), (25, "0.01"), (50, "0.03"), (100, "0.05"), (250, "0.1"),
                (500, "0.2"), (1000, "0.3"), (2500, "0.5"), (5000, "1")]),
    ),
    "miner": (
        _tiers([(5, "0"), (10, "0.07"), (25, "0.25"), (50, "1"), (75, "1.5"), (100, "2"), (120, "5")]),
        _tiers([(5, "0"), (8, "0"), (14, "0.02"), (22, "0.05"), (35, "0.1"), (55, "0.2"), (76, "0.4")]),
    ),
    "games": (
        _tiers([(50, "0"), (100, "0.03"), (250, "0.05"), (500, "0.15"), (1000, "0.5"),
                (2000, "1"), (3000, "3"), (5000, "5"), (7500, "8"), (10000, "10")]),
        _tiers([(50, "0"), (100, "0"), (250, "0.01"), (500, "0.02"), (1000, "0.05"),
                (2000, "0.1"), (3000, "0.2"), (5000, "0.3"), (7500, "0.5"), (10000, "1")]),
    ),
    "level": (
        _tiers([(5, "0.03"), (10, "0.1"), (20, "0.5"), (30, "1"), (50, "3"), (75, "5"),
                (100, "8"), (150, "10"), (200, "12"), (250, "15"), (300, "20")]),
        _tiers([(5, "0"), (10, "0.02"), (20, "0.05"), (30, "0.1"), (50, "0.2"), (75, "0.3"),
                (100, "0.5"), (150, "0.7"), (200, "1"), (250, "1.5"), (300, "2")]),
    ),
}


def _num(v):
    if isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _same_tiers(stored, want) -> bool:
    """Список ступеней из настройки равен `want` (порядок по порогу, каждая ступень включена)."""
    if not isinstance(stored, list) or len(stored) != len(want):
        return False
    rows = []
    for t in stored:
        if not isinstance(t, dict):
            return False
        at, ton, xp = _num(t.get("at")), _num(t.get("ton", "0")), _num(t.get("xp", 0))
        if at is None or ton is None or xp is None or t.get("enabled", True) is not True:
            return False
        rows.append((at, ton, xp))
    rows.sort(key=lambda r: r[0])
    return all(r == (Decimal(at), Decimal(ton), Decimal(xp)) for r, (at, ton, xp) in zip(rows, want))


def _dump(tiers):
    return [{"at": at, "ton": ton, "xp": xp, "enabled": True} for at, ton, xp in tiers]


def _swap(forward: bool) -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT value_json FROM economy_settings WHERE key = :k"), {"k": KEY}).first()
    if row is None:
        return
    try:
        value = json.loads(row[0])
    except (TypeError, ValueError):
        return  # испорченное значение не чиним миграцией — его покажет и поправит владелец
    branches = value.get("branches") if isinstance(value, dict) else None
    if not isinstance(branches, dict):
        return
    changed = False
    for name, (old, new) in BRANCHES.items():
        b = branches.get(name)
        if not isinstance(b, dict):
            continue
        src, dst = (old, new) if forward else (new, old)
        if _same_tiers(b.get("tiers"), src):
            b["tiers"] = _dump(dst)
            changed = True
    if changed:
        bind.execute(
            sa.text("UPDATE economy_settings SET value_json = :v WHERE key = :k"),
            {"v": json.dumps(value, ensure_ascii=False), "k": KEY},
        )


def upgrade() -> None:
    _swap(True)


def downgrade() -> None:
    _swap(False)
