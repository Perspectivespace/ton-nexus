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
"""

from __future__ import annotations

import argparse
import json
import random
from decimal import Decimal, ROUND_HALF_EVEN

# --- умолчания кода (economy_seed.py, вариант A) ---
RATE = 0.00013889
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
CAPS = {
    "power": 5,
    "capacity": 6,
    "acceleration": 20,
    "luck": 20,
    "stability": 25,
}
WEIGHTS = {
    "power": 475,
    "capacity": 475,
    "acceleration": 20,
    "luck": 15,
    "stability": 15,
}
STATS = tuple(WEIGHTS)
LUCK_MIN_BP = -100
LUCK_MAX_BP = 500
LUCK_FULL_BP = 500

LEVELS = (5, 10, 20, 40, 60, 76)
HORIZONS = (30, 120, 365)
SEED = 301
RUNS = 4000

# --- умолчания моделей (фаза 1, не настройки игры) ---
PAYBACK_DAYS = 120
RETURN_SHARE = 0.70  # доля вложений, которую майнер может вернуть сверх бесплатной базы
LIFETIME_DAYS = 180
COLLECT_FEE = 0.20
MIGRATION_DAYS = 90
TEST_RATE = 0.005  # ставка, которую владелец ставил на тесте; в код не входит
DIMINISH = 0.985  # отвергнутая убывающая отдача: каждый следующий успех слабее


def D(x) -> Decimal:
    return Decimal(str(x))


def luck_range_bp(luck: int) -> tuple[int, int]:
    scale = D(min(LUCK_FULL_BP, max(0, (luck - 1) * 20))) / D(LUCK_FULL_BP)
    lo = int((D(LUCK_MIN_BP) * scale).to_integral_value(rounding=ROUND_HALF_EVEN))
    hi = int((D(LUCK_MAX_BP) * scale).to_integral_value(rounding=ROUND_HALF_EVEN))
    return min(lo, hi), max(lo, hi)


def luck_ev_factor(luck: int) -> float:
    lo, hi = luck_range_bp(luck)
    # равномерный бросок целых bp, как random.randint в claim()
    return 1.0 + ((lo + hi) / 2.0) / 10000.0


def stability_relief_bp(stability: int, decay: int = DECAY, stability_cap: int = CAPS["stability"]) -> int:
    max_relief = max(0, decay // 2)
    span = int(stability_cap) - 1
    if span <= 0 or max_relief <= 0:
        return 0
    steps = max(0, int(stability) - 1)
    return min(max_relief, max_relief * steps // span)


def success_chance_bp(stat_level: int, stability: int) -> int:
    relief = stability_relief_bp(stability)
    effective_decay = max(0, DECAY - relief)
    bp = SUCCESS_BASE - effective_decay * (stat_level - 1)
    return max(SUCCESS_MIN, min(SUCCESS_MAX, bp))


def attempt_cost(total_levels: int) -> float:
    extra = max(0, total_levels - 5)
    return BASE_COST + COST_SCALE * extra


def hourly_current(levels: dict[str, int], rate: float = RATE) -> float:
    power = levels["power"]
    capacity = levels["capacity"]
    raw = rate * (1.0 + POWER_MULT * (power - 1)) * (1.0 + CAP_MULT * (capacity - 1))
    return raw * luck_ev_factor(levels["luck"])


def cycle_hours(acceleration: int) -> float:
    return CYCLE_H * (1.0 + ACCEL_PER_LEVEL * (max(1, acceleration) - 1))


def pick_stat(levels: dict[str, int], rng: random.Random) -> str:
    items = [(s, WEIGHTS[s]) for s in STATS if levels[s] < CAPS[s]]
    total = sum(w for _, w in items)
    r = rng.uniform(0.0, total)
    upto = 0.0
    for stat, weight in items:
        upto += weight
        if r <= upto:
            return stat
    return items[-1][0]


def simulate_steps(rate: float = RATE, runs: int = RUNS, seed: int = SEED) -> dict[int, dict]:
    """Средние траты и доход на каждом суммарном уровне 5..76."""
    rng = random.Random(seed)
    max_lv = 76
    spend_at = {lv: [] for lv in range(5, max_lv + 1)}
    daily_at = {lv: [] for lv in range(5, max_lv + 1)}
    hourly_at = {lv: [] for lv in range(5, max_lv + 1)}

    for _ in range(runs):
        levels = {s: 1 for s in STATS}
        spent = 0.0
        seen = set()

        def snap(total: int) -> None:
            if 5 <= total <= max_lv and total not in seen:
                seen.add(total)
                spend_at[total].append(spent)
                h = hourly_current(levels, rate)
                hourly_at[total].append(h)
                daily_at[total].append(h * 24.0)

        snap(5)
        guard = 0
        while sum(levels.values()) < max_lv and guard < 30000:
            guard += 1
            total = sum(levels.values())
            spent += attempt_cost(total)
            stat = pick_stat(levels, rng)
            if rng.randint(1, 10000) <= success_chance_bp(levels[stat], levels["stability"]):
                levels[stat] += 1
                snap(sum(levels.values()))

    rows = {}
    for lv in range(5, max_lv + 1):
        spent = sum(spend_at[lv]) / len(spend_at[lv])
        daily = sum(daily_at[lv]) / len(daily_at[lv])
        hourly = sum(hourly_at[lv]) / len(hourly_at[lv])
        rows[lv] = {"spent": spent, "daily": daily, "hourly": hourly}
    for lv in range(5, max_lv):
        rows[lv]["level_cost"] = rows[lv + 1]["spent"] - rows[lv]["spent"]
        delta = rows[lv + 1]["daily"] - rows[lv]["daily"]
        rows[lv]["level_payback_days"] = (rows[lv]["level_cost"] / delta) if delta > 1e-15 else None
    rows[max_lv]["level_cost"] = None
    rows[max_lv]["level_payback_days"] = None
    return rows


def extra_paid(daily_extra: float, days: int, cap_extra: float, live_days: int | None = None) -> float:
    live = days if live_days is None else min(days, live_days)
    return min(cap_extra, max(0.0, daily_extra) * live)


def free_paid(daily_base: float, days: int, fee: float = 0.0) -> float:
    return daily_base * (1.0 - fee) * days


def model_rows(steps: dict[int, dict], kind: str) -> dict[int, dict]:
    """Доход и выплаты модели на контрольных уровнях.

    Общая база дохода новых моделей: бесплатная суточная база кода плюс прибавка
    от вложений. Цена попытки и шансы — как сейчас, колесо не меняется.
    """
    base_daily = RATE * 24.0
    fee = COLLECT_FEE if kind == "fee_cap" else 0.0
    live_days = LIFETIME_DAYS if kind == "lifetime" else None
    # Срок возврата доли RETURN_SHARE: у срока службы это весь срок жизни,
    # у потолка и комиссии — целевые PAYBACK_DAYS.
    share_days = LIFETIME_DAYS if kind == "lifetime" else PAYBACK_DAYS

    def daily_parts(spent: float) -> tuple[float, float, float]:
        extra_gross = (spent * RETURN_SHARE / share_days) if spent > 0 else 0.0
        extra_net = extra_gross * (1.0 - fee)
        daily_net = (base_daily + extra_gross) * (1.0 - fee)
        return daily_net, extra_net, extra_gross

    daily_by_lv = {lv: daily_parts(steps[lv]["spent"])[0] for lv in range(5, 77)}
    out = {}
    for lv in LEVELS:
        spent = steps[lv]["spent"]
        daily, extra_net, _extra_gross = daily_parts(spent)
        cap_extra = spent * RETURN_SHARE
        payouts = {}
        for days in HORIZONS:
            payouts[days] = free_paid(base_daily, days, fee) + extra_paid(
                extra_net, days, cap_extra, live_days
            )
        free_net_daily = base_daily * (1.0 - fee)
        out[lv] = {
            "spent": spent,
            "hourly": daily / 24.0,
            "daily": daily,
            "extra_daily": extra_net,
            "level_cost": steps[lv]["level_cost"],
            "payouts": payouts,
            "cap_extra": cap_extra,
            "cum_payback_days": (spent / daily) if spent > 0 and daily > 0 else 0.0,
            "days_to_return_share": (
                (spent * RETURN_SHARE / extra_net) if spent > 0 and extra_net > 1e-15 else None
            ),
            "level_payback_days": None,
            "margin_365": None,
            "margin_365_extra": None,
        }
        if lv < 76:
            delta = daily_by_lv[lv + 1] - daily
            cost = steps[lv]["level_cost"]
            out[lv]["level_payback_days"] = (cost / delta) if delta > 1e-15 else None
        p365 = payouts[365]
        if spent > 0:
            out[lv]["margin_365"] = (spent - p365) / spent
            free_year = free_net_daily * 365
            out[lv]["margin_365_extra"] = (spent - (p365 - free_year)) / spent
    return out


def rejected_diminish(steps: dict[int, dict]) -> dict[int, dict]:
    """Убывающая отдача без равного шага. Потолок 70% держит маржу, но окуп уровней разъезжается."""
    base_daily = RATE * 24.0
    first_cost = steps[5]["level_cost"]
    inc = first_cost / PAYBACK_DAYS
    extra = {5: 0.0}
    acc = 0.0
    for lv in range(5, 76):
        acc += inc
        extra[lv + 1] = acc
        inc *= DIMINISH
    out = {}
    for lv in LEVELS:
        spent = steps[lv]["spent"]
        daily = base_daily + extra[lv]
        cap_extra = spent * RETURN_SHARE
        payouts = {
            days: free_paid(base_daily, days) + extra_paid(extra[lv], days, cap_extra)
            for days in HORIZONS
        }
        level_payback = None
        if lv < 76:
            delta = extra[lv + 1] - extra[lv]
            level_payback = steps[lv]["level_cost"] / delta if delta > 1e-15 else None
        p365 = payouts[365]
        out[lv] = {
            "spent": spent,
            "hourly": daily / 24.0,
            "daily": daily,
            "level_cost": steps[lv]["level_cost"],
            "level_payback_days": level_payback,
            "payouts": payouts,
            "margin_365": ((spent - p365) / spent) if spent > 0 else None,
        }
    return out


def current_payouts(steps: dict[int, dict]) -> dict[int, dict]:
    out = {}
    for lv in LEVELS:
        daily = steps[lv]["daily"]
        spent = steps[lv]["spent"]
        payouts = {days: daily * days for days in HORIZONS}
        out[lv] = {
            "spent": spent,
            "hourly": steps[lv]["hourly"],
            "daily": daily,
            "level_cost": steps[lv]["level_cost"],
            "level_payback_days": steps[lv]["level_payback_days"],
            "cum_payback_days": (spent / daily) if spent > 0 else 0.0,
            "payouts": payouts,
            "margin_365": ((spent - payouts[365]) / spent) if spent > 0 else None,
        }
    return out


def migration_cost(steps_code: dict[int, dict], steps_test: dict[int, dict], models: dict) -> dict:
    """Цена правила «доход в час не ниже нынешнего» на MIGRATION_DAYS.

    Считается на одного игрока данного уровня. Число игроков в базе этот скрипт не читает.
    """
    result = {"days": MIGRATION_DAYS, "code_rate": {}, "test_rate": {}}
    for label, steps in (("code_rate", steps_code), ("test_rate", steps_test)):
        for model_name, rows in models.items():
            per_level = {}
            for lv in LEVELS:
                old_daily = steps[lv]["daily"]
                new_daily = rows[lv]["daily"]
                # на тесте новая кривая всё равно считается от ставки кода:
                # иначе сохранение 0.005 вместе с новой кривой снова делает новичков слишком быстрыми.
                gap = max(0.0, old_daily - new_daily)
                per_level[lv] = {
                    "old_daily": old_daily,
                    "new_daily": new_daily,
                    "floor_daily": max(old_daily, new_daily),
                    "extra_per_player": gap * MIGRATION_DAYS,
                }
            result[label][model_name] = per_level
    return result


def fmt(x, digits=4):
    if x is None:
        return "—"
    return f"{x:.{digits}f}"


def print_report(payload: dict) -> None:
    print("issue #301 miner curve")
    print(f"seed={SEED} runs={RUNS}")
    print()
    print("CURRENT code rate", RATE)
    print("level spent hourly daily level_cost level_payback cum_payback p30 p120 p365 margin365")
    for lv in LEVELS:
        r = payload["current"][lv]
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
    print("CURRENT test rate", TEST_RATE)
    for lv in LEVELS:
        r = payload["current_test"][lv]
        print(
            lv,
            fmt(r["spent"]),
            fmt(r["hourly"], 8),
            fmt(r["daily"], 6),
            fmt(r["cum_payback_days"], 1),
            fmt(r["margin_365"], 3),
        )
    for name in ("lifetime", "payout_cap", "fee_cap"):
        print()
        print("MODEL", name)
        print("level spent hourly daily level_cost level_payback days_to_share p30 p120 p365 margin365 margin_extra")
        for lv in LEVELS:
            r = payload["models"][name][lv]
            print(
                lv,
                fmt(r["spent"]),
                fmt(r["hourly"], 8),
                fmt(r["daily"], 6),
                fmt(r["level_cost"]),
                fmt(r["level_payback_days"], 1),
                fmt(r["days_to_return_share"], 1),
                fmt(r["payouts"][30]),
                fmt(r["payouts"][120]),
                fmt(r["payouts"][365]),
                fmt(r["margin_365"], 3),
                fmt(r["margin_365_extra"], 3),
            )
    print()
    print("MIGRATION extra TON per player for", MIGRATION_DAYS, "days")
    mig = payload["migration"]
    for label in ("code_rate", "test_rate"):
        print(label)
        for model_name, rows in mig[label].items():
            bits = " ".join(f"L{lv}:{fmt(rows[lv]['extra_per_player'], 4)}" for lv in LEVELS)
            print(" ", model_name, bits)
    print()
    print("REJECTED diminish", DIMINISH)
    for lv in LEVELS:
        r = payload["rejected_diminish"][lv]
        print(
            lv,
            fmt(r["hourly"], 8),
            fmt(r["daily"], 6),
            fmt(r["level_payback_days"], 1),
            fmt(r["payouts"][365]),
            fmt(r["margin_365"], 3),
        )


def build() -> dict:
    steps = simulate_steps(RATE)
    steps_test = simulate_steps(TEST_RATE)
    models = {
        "lifetime": model_rows(steps, "lifetime"),
        "payout_cap": model_rows(steps, "payout_cap"),
        "fee_cap": model_rows(steps, "fee_cap"),
    }
    # migration compares current income at that rate with new model income (code-rate curve)
    payload = {
        "assumptions": {
            "seed": SEED,
            "runs": RUNS,
            "payback_days": PAYBACK_DAYS,
            "return_share": RETURN_SHARE,
            "lifetime_days": LIFETIME_DAYS,
            "collect_fee": COLLECT_FEE,
            "diminish_rejected": DIMINISH,
            "migration_days": MIGRATION_DAYS,
            "mining": "24/7, сбор в конце цикла, сразу новый цикл, простой на усиление не вычитается",
            "luck": "матожидание равномерного броска",
            "tokens": "Фокус, Запрет и бонус успеха не используются",
        },
        "current": current_payouts(steps),
        "current_test": current_payouts(steps_test),
        "models": models,
        "rejected_diminish": rejected_diminish(steps),
        "migration": migration_cost(steps, steps_test, models),
        "checks": {
            "cost_72": attempt_cost(72),
            "cost_76": attempt_cost(76),
            "max_mult_no_luck": (1 + POWER_MULT * 4) * (1 + CAP_MULT * 5),
            "luck20_ev": luck_ev_factor(20),
            "cycle_acc20": cycle_hours(20),
            "base_daily": RATE * 24,
        },
    }
    return payload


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
