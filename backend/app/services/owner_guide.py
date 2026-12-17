"""Числа для «Гида владельца» (экран команды, только владелец и админы).

Все значения читаются из текущих настроек владельца тем же способом, что и экраны, которые их применяют,
поэтому текст гида не расходится с кабинетом. Адресов кошельков, мемо и чужих id здесь нет.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import withdraw_limits as wl
from app.services.economy import get_setting
from app.services.help_facts import _ton
from app.services.ton_deposits import deposits_enabled
from app.services.ton_payouts import get_config as payout_config
from app.services.withdraw import min_withdraw


def _num(value: Any, default: Any) -> str:
    """Число настройки строкой без хвостовых нулей; нечитаемое — умолчание."""
    try:
        d = Decimal(str(value).strip().replace(",", "."))
        if not d.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError, AttributeError):
        d = Decimal(str(default))
    return _ton(d)


async def facts(session: AsyncSession) -> dict[str, Any]:
    deposits = await get_setting(session, "ton_deposits")
    payouts = await payout_config(session)
    limits_raw = await get_setting(session, wl.KEY)
    limits = wl.merged(limits_raw)
    user = wl.user_limits(limits_raw)
    miner_rate = await get_setting(session, "miner_base_rate")
    daily = await get_setting(session, "daily_rewards")

    dep = deposits if isinstance(deposits, dict) else {}
    mode = limits.get("mode") if limits.get("mode") in ("manual", "auto") else wl.DEFAULT["mode"]

    daily_out: dict[str, dict[str, Any]] = {}
    if isinstance(daily, dict):
        for day in range(1, 8):
            row = daily.get(f"day_{day}")
            if isinstance(row, dict):
                daily_out[f"day_{day}"] = {
                    "ton": _num(row.get("ton", 0), 0),
                    "xp": int(row.get("xp") or 0) if str(row.get("xp") or 0).lstrip("-").isdigit() else 0,
                    "focus": int(row.get("focus") or 0) if str(row.get("focus") or 0).isdigit() else 0,
                }

    return {
        "deposit": {
            "enabled": deposits_enabled(dep),
            "min_ton": _num(dep.get("min_ton", "0.1"), "0.1"),
        },
        "payout": {"enabled": bool(payouts.enabled)},
        "withdraw": {
            "min_ton": _ton(await min_withdraw(session)),
            "max_per_request_ton": _ton(user.max_per_request),
            "daily_per_user_ton": _ton(user.daily_per_user),
            "cooldown_hours": int(user.cooldown_hours),
            "linked_wallet_only": bool(user.linked_wallet_only),
            "review_threshold_ton": _ton(wl.review_threshold(limits_raw)),
            "mode": mode,
            "alerts_enabled": limits.get("alerts_enabled") is not False,
            "alert_threshold_ton": _num(limits.get("alert_threshold_ton"), wl.DEFAULT["alert_threshold_ton"]),
        },
        "miner": {
            "ton_per_hour": _num(
                miner_rate.get("ton_per_hour") if isinstance(miner_rate, dict) else None,
                "0",
            ),
        },
        "daily": daily_out,
    }
