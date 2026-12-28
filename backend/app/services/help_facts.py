"""Сводка для экрана «Помощь»: числа, которые игрок видит в текстах.

Только то, что уже проверяют пополнение, вывод, реклама, арена, тариф «Перехода»,
майнер, усиление и ежедневные награды. Адресов кошельков, мемо и чужих id здесь нет —
их нельзя подмешать в ответ. Порог ручной проверки и антифрод сюда не попадают.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.achievements import MINER_STATS, miner_level_max
from app.services.arena_config import FILL_TIMEOUT_S, stake_nano
from app.services.arena_rooms import commission_bps
from app.services.city_ads import load_config
from app.services.daily import week_rewards
from app.services.economy import dec, get_setting
from app.services.economy_seed import DEFAULTS
from app.services.referrals import load_config as load_referral_config
from app.services.referrals import ton_out as referral_ton
from app.services.task_tariff import DEFAULT as TARIFF_DEFAULT
from app.services.task_tariff import KEY as TARIFF_KEY
from app.services.task_tariff import TaskTariffError, nano_to_ton, normalize
from app.services.ton_deposits import MAX_DEPOSIT_TON, deposits_enabled
from app.services.withdraw import min_withdraw, user_limits
from app.services.withdraw_limits import fmt as limit_ton


def commission_percent(bp: int) -> str:
    """Целые bp → проценты строкой: 1000 → «10», 1050 → «10.5»."""
    whole, frac = divmod(int(bp), 100)
    if frac == 0:
        return str(whole)
    return f"{whole}.{frac:02d}".rstrip("0")


def _ton(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _ton_field(raw: Any, default: str) -> str:
    """Число настройки строкой без хвостовых нулей; нечитаемое — умолчание."""
    try:
        d = dec(raw)
        if not d.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError, ArithmeticError):
        d = dec(default)
    return _ton(d)


def _int_field(raw: Any, default: int) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return default
    return n


async def _visit(session: AsyncSession) -> dict[str, Any]:
    raw = await get_setting(session, TARIFF_KEY)
    try:
        visit = normalize(raw if isinstance(raw, dict) else TARIFF_DEFAULT)["visit"]
    except TaskTariffError:
        visit = normalize(TARIFF_DEFAULT)["visit"]
    bp = int(visit["commission_bp"])
    return {
        "reward_ton": str(visit["reward"]),
        "commission_bp": bp,
        "commission_percent": commission_percent(bp),
    }


async def _withdraw(session: AsyncSession) -> dict[str, Any]:
    """Общие лимиты вывода так, как их применяет `create_request` (0 — выключено).
    Порог ручной проверки и личный остаток игрока сюда не попадают."""
    lim = await user_limits(session)
    return {
        "min_ton": _ton(await min_withdraw(session)),
        "max_per_request_ton": limit_ton(lim.max_per_request),
        "daily_per_user_ton": limit_ton(lim.daily_per_user),
        "cooldown_hours": lim.cooldown_hours,
        "linked_wallet_only": lim.linked_wallet_only,
    }


async def _miner(session: AsyncSession) -> dict[str, Any]:
    """Ставка, потолки, максимум уровня и усиление — те же ключи, что читают miner / upgrade."""
    rate_default = str(DEFAULTS["miner_base_rate"][0]["ton_per_hour"])
    rate_raw = await get_setting(session, "miner_base_rate")
    rate = _ton_field(rate_raw.get("ton_per_hour") if isinstance(rate_raw, dict) else None, rate_default)

    caps_default = DEFAULTS["soft_caps"][0]
    caps_raw = await get_setting(session, "soft_caps")
    caps: dict[str, int] = {}
    caps_ok = isinstance(caps_raw, dict)
    if caps_ok:
        for key in MINER_STATS:
            try:
                n = int(caps_raw.get(key, caps_default[key]))
            except (TypeError, ValueError):
                caps_ok = False
                break
            if n < 0:
                caps_ok = False
                break
            caps[key] = n
        if caps_ok and sum(caps.values()) <= 0:
            caps_ok = False
    if not caps_ok:
        caps = {key: int(caps_default[key]) for key in MINER_STATS}

    base_default = str(DEFAULTS["upgrade_base_cost"][0]["ton"])
    base_raw = await get_setting(session, "upgrade_base_cost")
    boost_base = _ton_field(base_raw.get("ton") if isinstance(base_raw, dict) else None, base_default)

    step_default = str(DEFAULTS["upgrade_cost_scale"][0]["per_total_levels"])
    step_raw = await get_setting(session, "upgrade_cost_scale")
    boost_step = _ton_field(step_raw.get("per_total_levels") if isinstance(step_raw, dict) else None, step_default)

    chance_default = int(DEFAULTS["upgrade_success_base_bp"][0]["base"])
    chance_raw = await get_setting(session, "upgrade_success_base_bp")
    chance_bp = _int_field(chance_raw.get("base") if isinstance(chance_raw, dict) else None, chance_default)
    if chance_bp < 0:
        chance_bp = chance_default

    return {
        "base_rate_ton_per_hour": rate,
        "caps": caps,
        "level_max": await miner_level_max(session),
        "boost_base_ton": boost_base,
        "boost_step_ton": boost_step,
        "boost_chance_percent": commission_percent(chance_bp),
    }


async def _daily(session: AsyncSession) -> dict[str, Any]:
    """Награды 7-дневного круга так, как их считает daily.week_rewards."""
    cfg = await get_setting(session, "daily_rewards")
    week = week_rewards(cfg if isinstance(cfg, dict) else {})
    days: list[str] = []
    amounts: list[Decimal] = []
    fallback = DEFAULTS["daily_rewards"][0]
    for row in week:
        day_key = f"day_{row['day']}"
        default_ton = str(fallback[day_key]["ton"])
        ton = _ton_field(row.get("ton"), default_ton)
        days.append(ton)
        amounts.append(dec(ton))
    return {
        "days": days,
        "min_ton": _ton(min(amounts)),
        "max_ton": _ton(max(amounts)),
        "week_total_ton": _ton(sum(amounts, Decimal("0"))),
    }


async def _referral(session: AsyncSession) -> dict[str, Any]:
    """Награда и целевой уровень так, как их читает GET /referrals. Кодов и списка друзей здесь нет."""
    cfg = await load_referral_config(session)
    return {
        "reward_ton": referral_ton(cfg["ton"]),
        "target_level": int(cfg["target_level"]),
    }


async def facts(session: AsyncSession) -> dict[str, Any]:
    """Числа для «Помощи». Настройки владельца читаются так же, как экраны, которые их применяют."""
    deposits = await get_setting(session, "ton_deposits") or {}
    ads = await load_config(session)
    bp = await commission_bps(session)
    return {
        "deposit": {
            "enabled": deposits_enabled(deposits),
            "min_ton": str(deposits.get("min_ton", "0.1")) if isinstance(deposits, dict) else "0.1",
            "max_ton": _ton(MAX_DEPOSIT_TON),
        },
        "withdraw": await _withdraw(session),
        "ads": {
            "min_level": int(ads["min_level"]),
            "min_days": int(ads["min_days"]),
            "max_days": int(ads["max_days"]),
            "price_per_day": {fmt: str(row["price_day"]) for fmt, row in ads["prices"].items()},
        },
        "arena": {
            "commission_bp": bp,
            "commission_percent": commission_percent(bp),
            "stake_ton": nano_to_ton(stake_nano()),
            "fill_timeout_s": FILL_TIMEOUT_S,
        },
        "visit": await _visit(session),
        "miner": await _miner(session),
        "daily": await _daily(session),
        "referral": await _referral(session),
    }
