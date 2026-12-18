"""Числа для «Гида владельца» (экран команды, только владелец и админы).

Все значения читаются из текущих настроек владельца тем же способом, что и экраны, которые их применяют,
поэтому текст гида не расходится с кабинетом. Адресов кошельков, мемо и чужих id здесь нет.
"""

from __future__ import annotations

import copy
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import achievement_rules, economy_admin, withdraw_limits as wl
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

    result = {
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
    result["settings"] = await all_settings(session)
    return result


# Поля с адресами кошельков: в гид не попадают никогда. Вместо адреса — только «задан ли он».
ADDRESS_FIELDS = {"project_address", "payout_wallet"}
# Поля, скрытые в кабинете (решено не использовать): в гиде их тоже нет.
HIDDEN_FIELDS = {"withdraw_limits": ("global_daily_ton", "global_cap_action"), "achievements": ("start_at",)}
_ADDRESS_RE = re.compile(r"^(UQ|EQ|kQ|0Q)[A-Za-z0-9_-]{46}$|^-?\d:[0-9a-fA-F]{64}$")


def _strip(value: Any, drop: tuple[str, ...] = ()) -> Any:
    """Копия значения без адресов и скрытых полей (на любой глубине)."""
    if isinstance(value, dict):
        return {
            k: _strip(v, drop)
            for k, v in value.items()
            if k not in ADDRESS_FIELDS and k not in drop
        }
    if isinstance(value, list):
        return [_strip(v, drop) for v in value]
    if isinstance(value, str) and _ADDRESS_RE.match(value.strip()):
        return None
    return value


def _pool(branches: dict[str, Any]) -> str:
    total = Decimal(0)
    for b in branches.values():
        if not isinstance(b, dict) or b.get("enabled") is False:
            continue
        for t in b.get("tiers") or []:
            if isinstance(t, dict) and t.get("enabled") is not False:
                try:
                    total += Decimal(str(t.get("ton", 0)))
                except Exception:  # noqa: BLE001 — битая ступень не должна ломать гид
                    pass
    return _ton(total)


async def all_settings(session: AsyncSession) -> dict[str, Any]:
    """Текущие значения всех настроек кабинета владельца, как их видит кабинет, без адресов кошельков."""
    out: dict[str, Any] = {}
    for view in await economy_admin.list_settings(session):
        value = copy.deepcopy(view.value)
        if view.key == "achievements":
            value = achievement_rules.merged(value) if isinstance(value, dict) else value
        out[view.key] = _strip(value, HIDDEN_FIELDS.get(view.key, ()))

    pay = await payout_config(session)
    dep_raw = await get_setting(session, "ton_deposits")
    dep_raw = dep_raw if isinstance(dep_raw, dict) else {}
    pay_raw = await get_setting(session, "ton_payouts")
    pay_raw = pay_raw if isinstance(pay_raw, dict) else {}
    if isinstance(out.get("ton_deposits"), dict):
        out["ton_deposits"]["enabled"] = deposits_enabled(dep_raw)
        out["ton_deposits"]["address_set"] = bool(str(dep_raw.get("project_address") or "").strip())
    if isinstance(out.get("ton_payouts"), dict):
        out["ton_payouts"]["enabled"] = bool(pay.enabled)
        out["ton_payouts"]["address_set"] = bool(str(pay_raw.get("payout_wallet") or "").strip())
    if isinstance(out.get("withdraw_limits"), dict):
        out["withdraw_limits"] = {**out["withdraw_limits"], **{
            k: v for k, v in _strip(wl.merged(await get_setting(session, wl.KEY)), HIDDEN_FIELDS["withdraw_limits"]).items()
        }}
    ach = out.get("achievements")
    if isinstance(ach, dict) and isinstance(ach.get("branches"), dict):
        ach["pool_ton"] = _pool(ach["branches"])
        ach["tiers_total"] = sum(len(b.get("tiers") or []) for b in ach["branches"].values() if isinstance(b, dict))
    return out
