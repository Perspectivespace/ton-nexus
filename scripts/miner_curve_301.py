#!/usr/bin/env python3
"""Расчёт кривой майнера для issue #301. Код игры не меняет.

Запуск из корня репозитория:
    python3 scripts/miner_curve_301.py
    python3 scripts/miner_curve_301.py --json

Формулы сверены с main:
    backend/app/services/miner.py
    backend/app/services/upgrade.py
    backend/app/services/upgrade_cost.py
    backend/app/services/economy_seed.py
    backend/app/services/economy_admin.py
"""

from __future__ import annotations

import argparse
import json
import random
from decimal import Decimal, ROUND_HALF_EVEN

RATE = 0.00013889
TEST_RATE = 0.005
POWER_MULT = 0.30
CAP_MULT = 0.10
CYCLE_H = 12.0
ACCEL_PER_LEVEL = 0.06
BASE_COST = 0.02
COST_SCALE = 0.015
SUCCESS_BASE = 7500
SUCCESS_MIN = 1500
SUCCESS_MAX = 9500
DECAY = 200
CAPS = {"power": 5, "capacity": 6, "acceleration": 20, "luck": 20, "stability": 25}
WEIGHTS = {"power": 475, "capacity": 475, "acceleration": 20, "luck": 15, "stability": 15}
STATS = tuple(WEIGHTS)
LUCK_MIN_BP = -100
LUCK_MAX_BP = 500
LUCK_FULL_BP = 500

# Уровень майнера — сумма пяти статов. Каждый стат стартует с 1, поэтому минимум 5.
# Строки 1 и 3 в таблице — недостижимые суммы, скрипт их помечает.
REPORT_LEVELS = (1, 3, 5, 6, 8, 10, 20, 40, 60, 76)
HORIZONS = (30, 120, 365)
SEED = 301
RUNS = 4000

MIN_PAYBACK_DAYS = 90
RETURN_SHARE = 0.80  # выплата майнера, включая базу, не больше 80% вложенного
MIGRATION_DAYS = 90

# Предложение весов. Мощность закрыта, пока сумма статов меньше 10.
PROPOSED_BANDS = (
    (5, {"power": 0, "capacity": 15, "acceleration": 30, "luck": 25, "stability": 30}),
    (10, {"power": 20, "capacity": 25, "acceleration": 20, "luck": 15, "stability": 20}),
    (20, {"power": 25, "capacity": 25, "acceleration": 20, "luck": 15, "stability": 15}),
)


def D(x) -> Decimal:
    return Decimal(str(x))


def luck_range_bp(luck: int) -> tuple[int, int]:
    scale = D(min(LUCK_FULL_BP, max(0, (luck - 1) * 20))) / D(LUCK_FULL_BP)
    lo = int((D(LUCK_MIN_BP) * scale).to_integral_value(rounding=ROUND_HALF_EVEN))
    hi = int((D(LUCK_MAX_BP) * scale).to_integral_value(rounding=ROUND_HALF_EVEN))
    return min(lo, hi), max(lo, hi)


def luck_factor(luck: int, mode: str) -> float:
    lo, hi = luck_range_bp(luck)
    if mode == "best":
        roll = hi
    elif mode == "worst":
        roll = lo
    else:
        roll = (lo + hi) / 2.0
    return 1.0 + roll / 10000.0


def stability_relief_bp(stability: int) -> int:
    max_relief = DECAY // 2
    span = CAPS["stability"] - 1
    steps = max(0, int(stability) - 1)
    return min(max_relief, max_relief * steps // span)


def success_chance_bp(stat_level: int, stability: int, boost_bp: int = 0) -> int:
    effective = max(0, DECAY - stability_relief_bp(stability))
    bp = SUCCESS_BASE - effective * (stat_level - 1) + boost_bp
    return max(SUCCESS_MIN, min(SUCCESS_MAX, bp))


def attempt_cost(total_levels: int) -> float:
    return BASE_COST + COST_SCALE * max(0, total_levels - 5)


def hourly_current(levels: dict[str, int], rate: float, luck_mode: str = "ev") -> float:
    raw = rate * (1.0 + POWER_MULT * (levels["power"] - 1)) * (1.0 + CAP_MULT * (levels["capacity"] - 1))
    return raw * luck_factor(levels["luck"], luck_mode)


def cycle_hours(acceleration: int) -> float:
    return CYCLE_H * (1.0 + ACCEL_PER_LEVEL * (max(1, acceleration) - 1))


def proposed_weights(total: int) -> dict[str, int]:
    chosen = PROPOSED_BANDS[0][1]
    for threshold, weights in PROPOSED_BANDS:
        if total >= threshold:
            chosen = weights
    return dict(chosen)


def pick_stat(levels: dict[str, int], rng: random.Random, weights: dict[str, int], caps: dict[str, int]) -> str | None:
    items = [(s, weights[s]) for s in STATS if levels[s] < caps[s] and weights[s] > 0]
    total = sum(w for _, w in items)
    if total <= 0:
        return None
    r = rng.uniform(0.0, total)
    upto = 0.0
    for stat, weight in items:
        upto += weight
        if r <= upto:
            return stat
    return items[-1][0]


def lucky_stat(levels: dict[str, int]) -> str | None:
    """Худший для проекта порядок: сначала Мощность, потом Ёмкость, потом Удача."""
    for stat in ("power", "capacity", "luck", "stability", "acceleration"):
        if levels[stat] < CAPS[stat]:
            return stat
    return None


def min_spend_to(level: int) -> float:
    """Нижняя граница трат: каждый успех с первой попытки, цена растёт с суммой."""
    if level <= 5:
        return 0.0
    spent = 0.0
    for total in range(5, level):
        spent += attempt_cost(total)
    return spent


def simulate_current(rate: float, mode: str, runs: int = RUNS, seed: int = SEED) -> dict[int, dict]:
    """mode=avg: случайное колесо и шанс. mode=lucky: каждый бросок успех, лучший стат, лучшая Удача."""
    rng = random.Random(seed)
    n = 1 if mode == "lucky" else runs
    luck_mode = "best" if mode == "lucky" else "ev"
    buckets = {lv: {"spent": [], "hourly": [], "daily": []} for lv in range(5, 77)}

    for _ in range(n):
        levels = {s: 1 for s in STATS}
        spent = 0.0
        seen = set()

        def snap() -> None:
            total = sum(levels.values())
            if total not in seen:
                seen.add(total)
                h = hourly_current(levels, rate, luck_mode)
                buckets[total]["spent"].append(spent)
                buckets[total]["hourly"].append(h)
                buckets[total]["daily"].append(h * 24.0)

        snap()
        guard = 0
        while sum(levels.values()) < 76 and guard < 40000:
            guard += 1
            total = sum(levels.values())
            spent += attempt_cost(total)
            if mode == "lucky":
                stat = lucky_stat(levels)
                ok = True
            else:
                stat = pick_stat(levels, rng, WEIGHTS, CAPS)
                ok = stat is not None and rng.randint(1, 10000) <= success_chance_bp(levels[stat], levels["stability"])
            if stat is None:
                break
            if ok:
                levels[stat] += 1
                snap()
        if sum(levels.values()) < 76:
            raise RuntimeError(f"stuck {levels}")

    rows = {}
    for lv in range(5, 77):
        spent = sum(buckets[lv]["spent"]) / len(buckets[lv]["spent"])
        hourly = sum(buckets[lv]["hourly"]) / len(buckets[lv]["hourly"])
        daily = sum(buckets[lv]["daily"]) / len(buckets[lv]["daily"])
        rows[lv] = {"spent": spent, "hourly": hourly, "daily": daily}
    for lv in range(5, 76):
        rows[lv]["level_cost"] = rows[lv + 1]["spent"] - rows[lv]["spent"]
        delta = rows[lv + 1]["daily"] - rows[lv]["daily"]
        rows[lv]["level_payback_days"] = (rows[lv]["level_cost"] / delta) if delta > 1e-15 else None
        rows[lv]["cum_payback_days"] = (rows[lv]["spent"] / rows[lv]["daily"]) if rows[lv]["spent"] else None
    rows[76]["level_cost"] = None
    rows[76]["level_payback_days"] = None
    rows[76]["cum_payback_days"] = rows[76]["spent"] / rows[76]["daily"]
    return rows


def payout_capped(daily: float, days: int, cap: float) -> float:
    if cap <= 0:
        return 0.0
    return min(cap, max(0.0, daily) * days)


def model_curve(kind: str, pace: str) -> dict[int, dict]:
    """Новая кривая. Доход зависит от числа успехов, не от того, какой стат выпал.

    pace=lucky: доход уровня подобран так, что удачливый игрок с минимальными тратами
    возвращает долю RETURN_SHARE ровно за MIN_PAYBACK_DAYS.
    pace=average: та же формула, но от средних трат. Удачливый тогда окупается быстрее 90 дней —
    этот вариант считается, чтобы показать дыру, и не рекомендуется.
    """
    avg = simulate_current(RATE, "avg")
    rows = {}
    for lv in range(5, 77):
        basis = min_spend_to(lv) if pace == "lucky" else avg[lv]["spent"]
        # На старте вложений нет: бесплатная база = 0, иначе проект сразу в минусе.
        daily = 0.0 if lv == 5 else RETURN_SHARE * basis / MIN_PAYBACK_DAYS
        if kind == "scaled" and lv > 5:
            # Тот же потолок, но шаг дохода пропорционален цене попытки на этом уровне.
            # Пересчёт ниже, после заполнения цен.
            daily = 0.0
        rows[lv] = {
            "spent_lucky": min_spend_to(lv),
            "spent_avg": avg[lv]["spent"],
            "daily": daily,
            "basis": basis,
        }

    if kind == "scaled":
        daily = 0.0
        rows[5]["daily"] = 0.0
        for lv in range(5, 76):
            # Прибавка шага: 80% цены одной удачной попытки возвращаются за 90 дней.
            daily += RETURN_SHARE * attempt_cost(lv) / MIN_PAYBACK_DAYS
            rows[lv + 1]["daily"] = daily

    for lv in range(5, 77):
        rows[lv]["hourly"] = rows[lv]["daily"] / 24.0
        for label, spent_key in (("lucky", "spent_lucky"), ("avg", "spent_avg")):
            spent = rows[lv][spent_key]
            daily = rows[lv]["daily"]
            cap = RETURN_SHARE * spent
            # Срок возврата доли: сколько дней копить 80% вложенного при этом доходе.
            share_days = (cap / daily) if daily > 1e-15 and spent > 0 else None
            full_days = (spent / daily) if daily > 1e-15 and spent > 0 else None
            payouts = {days: payout_capped(daily, days, cap) for days in HORIZONS}
            margin = ((spent - payouts[365]) / spent) if spent > 0 else None
            rows[lv][label] = {
                "spent": spent,
                "cap": cap,
                "share_payback_days": share_days,
                "full_payback_days": full_days,
                "payouts": payouts,
                "margin_365": margin,
            }
        if lv < 76:
            inc = rows[lv + 1]["daily"] - rows[lv]["daily"]
            lucky_cost = attempt_cost(lv)  # лучший случай: успех с первой попытки
            avg_cost = avg[lv]["level_cost"]
            rows[lv]["level_cost_lucky"] = lucky_cost
            rows[lv]["level_cost_avg"] = avg_cost
            rows[lv]["level_share_payback_lucky"] = (
                (RETURN_SHARE * lucky_cost / inc) if inc > 1e-15 else None
            )
            rows[lv]["level_share_payback_avg"] = (
                (RETURN_SHARE * avg_cost / inc) if inc > 1e-15 else None
            )
            rows[lv]["income_step_pct"] = (inc / rows[lv]["daily"] - 1.0) * 100 if rows[lv]["daily"] else None
        else:
            rows[lv]["level_cost_lucky"] = None
            rows[lv]["level_cost_avg"] = None
            rows[lv]["level_share_payback_lucky"] = None
            rows[lv]["level_share_payback_avg"] = None
    return rows


def current_report(rows: dict[int, dict]) -> dict[int, dict]:
    out = {}
    for lv in REPORT_LEVELS:
        if lv < 5:
            out[lv] = {"reachable": False}
            continue
        r = rows[lv]
        spent = r["spent"]
        daily = r["daily"]
        payouts = {days: daily * days for days in HORIZONS}
        out[lv] = {
            "reachable": True,
            "spent": spent,
            "hourly": r["hourly"],
            "daily": daily,
            "level_cost": r["level_cost"],
            "level_payback_days": r["level_payback_days"],
            "cum_payback_days": r["cum_payback_days"],
            "payouts": payouts,
            "margin_365": ((spent - payouts[365]) / spent) if spent > 0 else None,
        }
    return out


def migration(avg_code: dict, avg_test: dict, lucky_test: dict, model: dict) -> dict:
    """Цена пола «не ниже нынешнего» на 90 дней, на одного игрока уровня.

    Отдельно: немедленный пересчёт и перевод вложений в новую кривую.
    Живую базу скрипт не читает, поэтому только на одного игрока этого уровня.
    """
    out = {"code_avg": {}, "test_avg": {}, "test_lucky": {}}
    sources = {"code_avg": avg_code, "test_avg": avg_test, "test_lucky": lucky_test}
    for name, src in sources.items():
        for lv in (5, 10, 20, 40, 60, 76):
            old_daily = src[lv]["daily"]
            new_daily = model[lv]["daily"]
            spent = src[lv]["spent"]
            floor_extra = max(0.0, old_daily - new_daily) * MIGRATION_DAYS
            # Перевод вложений: игрок остаётся на новой кривой, уже выплаченное не отбирается.
            # Цена для проекта здесь 0 сверх новой кривой: будущий доход уже ограничен потолком.
            out[name][lv] = {
                "old_daily": old_daily,
                "new_daily": new_daily,
                "spent": spent,
                "old_cum_payback_days": src[lv]["cum_payback_days"],
                "floor_extra_90d": floor_extra,
                "recompute_daily_delta": new_daily - old_daily,
            }
    return out


def holes() -> dict:
    start = {s: 1 for s in STATS}
    capped = {"power": 5, "capacity": 6, "acceleration": 1, "luck": 1, "stability": 1}
    # Фокус на Мощность до потолка: вес 475*2, остальные как есть.
    focus_power = dict(WEIGHTS)
    focus_power["power"] = WEIGHTS["power"] * 2
    # Запрет Ёмкости.
    ban_cap = dict(WEIGHTS)
    ban_cap["capacity"] = 0
    # Запрет стата на потолке: вес и так 0, жетон тратится зря.
    at_cap = dict(WEIGHTS)
    at_cap["power"] = 0

    def share(weights, key):
        total = sum(weights.values())
        return weights[key] / total if total else 0.0

    return {
        "power_unlock_in_code": False,
        "power_share_start": share(WEIGHTS, "power"),
        "power_capacity_share_start": share(WEIGHTS, "power") + share(WEIGHTS, "capacity"),
        "focus_power_share": share(focus_power, "power"),
        "ban_capacity_power_share": share(ban_cap, "power"),
        "power_share_when_power_capped": share(at_cap, "power"),
        "test_one_power_payback_days": attempt_cost(5) / (hourly_current({**start, "power": 2}, TEST_RATE) * 24),
        "code_one_power_payback_days": attempt_cost(5) / (hourly_current({**start, "power": 2}, RATE) * 24),
        "test_caps_hourly": hourly_current({**capped, "capacity": 6}, TEST_RATE),
        "luck20_best_bonus": luck_factor(20, "best") - 1,
        "luck20_ev_bonus": luck_factor(20, "ev") - 1,
        "cycle_accel_1": cycle_hours(1),
        "cycle_accel_20": cycle_hours(20),
        "rate_field_has_max": False,
        "proposed_power_share_before_10": proposed_weights(5)["power"] / sum(proposed_weights(5).values()),
        "proposed_power_share_from_10": proposed_weights(10)["power"] / sum(proposed_weights(10).values()),
    }


def build() -> dict:
    avg_code = simulate_current(RATE, "avg")
    lucky_code = simulate_current(RATE, "lucky")
    avg_test = simulate_current(TEST_RATE, "avg")
    lucky_test = simulate_current(TEST_RATE, "lucky")
    flat = model_curve("flat_basis", "lucky")
    scaled = model_curve("scaled", "lucky")
    avg_paced = model_curve("flat_basis", "average")
    return {
        "assumptions": {
            "seed": SEED,
            "runs": RUNS,
            "min_payback_days": MIN_PAYBACK_DAYS,
            "return_share": RETURN_SHARE,
            "free_base": 0,
            "miner_level_min": 5,
        },
        "current_code_avg": current_report(avg_code),
        "current_code_lucky": current_report(lucky_code),
        "current_test_avg": current_report(avg_test),
        "current_test_lucky": current_report(lucky_test),
        "model_flat_lucky_pace": flat,
        "model_scaled_lucky_pace": scaled,
        "model_paced_on_average_DO_NOT_USE": avg_paced,
        "migration_scaled": migration(avg_code, avg_test, lucky_test, scaled),
        "holes": holes(),
        "checks": {
            "cost_5": attempt_cost(5),
            "cost_72": attempt_cost(72),
            "cost_76": attempt_cost(76),
            "min_spend_10": min_spend_to(10),
            "min_spend_76": min_spend_to(76),
        },
    }


def fmt(x, digits=4):
    if x is None:
        return "—"
    if isinstance(x, bool):
        return str(x)
    return f"{x:.{digits}f}"


def print_current(title: str, rows: dict) -> None:
    print(title)
    print("lv spent hourly daily level_cost level_pb cum_pb p30 p120 p365 margin")
    for lv in REPORT_LEVELS:
        r = rows[lv]
        if not r["reachable"]:
            print(lv, "unreachable")
            continue
        print(
            lv,
            fmt(r["spent"]),
            fmt(r["hourly"], 8),
            fmt(r["daily"], 6),
            fmt(r["level_cost"]),
            fmt(r["level_payback_days"], 1),
            fmt(r["cum_payback_days"], 1),
            fmt(r["payouts"][30]),
            fmt(r["payouts"][120]),
            fmt(r["payouts"][365]),
            fmt(r["margin_365"], 3),
        )
    print()


def print_model(title: str, rows: dict) -> None:
    print(title)
    print("lv daily lucky_spend avg_spend lucky_share_days avg_share_days step_lucky step_avg p365_lucky margin_lucky p365_avg margin_avg")
    for lv in REPORT_LEVELS:
        if lv < 5:
            print(lv, "unreachable")
            continue
        r = rows[lv]
        print(
            lv,
            fmt(r["daily"], 6),
            fmt(r["spent_lucky"]),
            fmt(r["spent_avg"]),
            fmt(r["lucky"]["share_payback_days"], 1),
            fmt(r["avg"]["share_payback_days"], 1),
            fmt(r["level_share_payback_lucky"], 1),
            fmt(r["level_share_payback_avg"], 1),
            fmt(r["lucky"]["payouts"][365]),
            fmt(r["lucky"]["margin_365"], 3),
            fmt(r["avg"]["payouts"][365]),
            fmt(r["avg"]["margin_365"], 3),
        )
    print()


def print_report(payload: dict) -> None:
    print("issue #301 phase 1b")
    print(f"seed={SEED} runs={RUNS} min_payback={MIN_PAYBACK_DAYS} return_share={RETURN_SHARE}")
    print()
    print_current("CURRENT code average", payload["current_code_avg"])
    print_current("CURRENT code lucky best rolls", payload["current_code_lucky"])
    print_current("CURRENT test 0.005 average", payload["current_test_avg"])
    print_current("CURRENT test 0.005 lucky best rolls", payload["current_test_lucky"])
    print_model("MODEL scaled, pace on lucky min spend", payload["model_scaled_lucky_pace"])
    print_model("MODEL flat basis, pace on lucky min spend", payload["model_flat_lucky_pace"])
    print_model("REJECT pace on average spend", payload["model_paced_on_average_DO_NOT_USE"])
    print("HOLES")
    for key, value in payload["holes"].items():
        print(f"  {key}: {value}")
    print()
    print("MIGRATION scaled")
    for name, rows in payload["migration_scaled"].items():
        print(name)
        for lv, row in rows.items():
            print(
                f"  L{lv} old_daily={fmt(row['old_daily'], 6)} new_daily={fmt(row['new_daily'], 6)} "
                f"old_pb={fmt(row['old_cum_payback_days'], 1)} floor90={fmt(row['floor_extra_90d'])} "
                f"delta={fmt(row['recompute_daily_delta'], 6)}"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = build()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_report(payload)


if __name__ == "__main__":
    main()
