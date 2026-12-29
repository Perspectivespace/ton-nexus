"""Owner economy switchboard — read/update economy_settings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.economy import EconomySetting
from app.services.arena_config import DEFAULT_COMMISSION_BPS, MAX_COMMISSION_BPS, MIN_COMMISSION_BPS
from app.services import achievement_rules, city_ads, integrity_rules, rate_limit, ratings, referrals, task_tariff, tower_prizes, withdraw_limits
from app.services.economy import get_setting
from app.services.economy_seed import DEFAULTS, seed_economy


class EconomyAdminError(Exception):
    pass


# Служебные ключи: в кабинет «Экономика» не отдаём и руками не правим.
INTERNAL_KEYS = frozenset({"support_chat_topics", "city_pause", "launch_checklist", "pending_release_notes"})


@dataclass
class SettingView:
    key: str
    value: Any
    description: str | None


def _fill_missing(key: str, value: Any) -> Any:
    """Ежедневка: в старой записи нет дней 4–6 — показываем их со значениями по умолчанию,
    чтобы в форме были все 7 дней (сохранение запишет их в базу)."""
    if key == "daily_rewards" and isinstance(value, dict):
        week = DEFAULTS[key][0]
        merged = {d: value.get(d, week[d]) for d in week}
        merged.update({k: v for k, v in value.items() if k not in merged})
        return merged
    if key == "arena" and isinstance(value, dict) and "commission_bp" not in value:
        return {**value, "commission_bp": DEFAULT_COMMISSION_BPS}
    if key == integrity_rules.KEY:
        return integrity_rules.merged(value)
    if key == achievement_rules.KEY:
        return achievement_rules.merged(value)
    if key == withdraw_limits.KEY:
        return withdraw_limits.merged(value)
    if key == rate_limit.KEY:
        return rate_limit.merged(value)
    if key == referrals.KEY:
        return referrals.merged(value)
    return value


async def list_settings(session: AsyncSession) -> list[SettingView]:
    await seed_economy(session)
    result = await session.execute(select(EconomySetting).order_by(EconomySetting.key))
    rows = {r.key: r for r in result.scalars().all()}
    views: list[SettingView] = []
    for key in sorted(set(rows) | set(DEFAULTS)):
        if key in INTERNAL_KEYS:
            continue
        if key in rows:
            r = rows[key]
            views.append(
                SettingView(key=r.key, value=_fill_missing(r.key, json.loads(r.value_json)), description=r.description)
            )
        else:
            val, desc = DEFAULTS[key]
            views.append(SettingView(key=key, value=val, description=desc))
    return views


async def get_setting_admin(session: AsyncSession, key: str) -> SettingView:
    await seed_economy(session)
    if key in INTERNAL_KEYS:
        raise EconomyAdminError(f"unknown key: {key}")
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == key))
    if row:
        return SettingView(key=row.key, value=_fill_missing(row.key, json.loads(row.value_json)), description=row.description)
    if key in DEFAULTS:
        val, desc = DEFAULTS[key]
        return SettingView(key=key, value=val, description=desc)
    raise EconomyAdminError(f"unknown key: {key}")


def _validate_value(key: str, value: Any) -> None:
    if key not in DEFAULTS:
        json.dumps(value)
        return
    sample = DEFAULTS[key][0]
    if type(sample) is not type(value) and not (
        isinstance(sample, dict) and isinstance(value, dict)
    ):
        if isinstance(sample, dict) and isinstance(value, dict):
            return
        raise EconomyAdminError(
            f"value type for {key} should match seed template ({type(sample).__name__})"
        )


async def _stored_withdraw_limits(session: AsyncSession) -> dict[str, Any] | None:
    """Сохранённые «Лимиты вывода» (или умолчания); битую запись не считаем — проверка пропускается."""
    try:
        return withdraw_limits.merged(await get_setting(session, withdraw_limits.KEY))
    except (KeyError, ValueError):
        return None


async def _stored_min_withdraw(session: AsyncSession) -> Decimal | None:
    """Действующий минимум вывода; нечитаемую запись не считаем — перекрёстная проверка пропускается."""
    try:
        return Decimal(str((await get_setting(session, withdraw_limits.MIN_KEY))["ton"]))
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None


async def set_setting(
    session: AsyncSession,
    *,
    key: str,
    value: Any,
    description: str | None = None,
) -> SettingView:
    if key in INTERNAL_KEYS:
        raise EconomyAdminError(f"unknown key: {key}")
    _validate_value(key, value)
    if key == tower_prizes.KEY:
        try:
            value = tower_prizes.normalize(value)
        except tower_prizes.PrizeConfigError as e:
            raise EconomyAdminError(str(e)) from e
    elif key in ratings.PRIZE_KEYS.values():
        try:
            value = ratings.normalize_prizes(key, value)
        except ratings.RatingError as e:
            raise EconomyAdminError(e.message) from e
    elif key == ratings.FRIEND_KEY:
        try:
            value = ratings.normalize_friend_rule(value)
        except ratings.RatingError as e:
            raise EconomyAdminError(e.message) from e
    elif key == "ton_wallet":
        value = _normalize_ton_wallet(value)
    elif key == "ton_deposits":
        value = _normalize_ton_deposits(value)
    elif key == "ton_payouts":
        value = _normalize_ton_payouts(value)
    elif key == "arena":
        value = _normalize_arena(value)
    elif key == task_tariff.KEY:
        try:
            value = task_tariff.normalize(value)
        except task_tariff.TaskTariffError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == city_ads.KEY:
        try:
            value = city_ads.normalize(value)
        except city_ads.CityAdError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == withdraw_limits.KEY:
        try:
            value = withdraw_limits.normalize(value, min_ton=await _stored_min_withdraw(session))
        except withdraw_limits.WithdrawLimitsError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == withdraw_limits.MIN_KEY:
        try:
            value = withdraw_limits.normalize_min(value, await _stored_withdraw_limits(session))
        except withdraw_limits.WithdrawLimitsError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == integrity_rules.KEY:
        try:
            value = integrity_rules.normalize(value)
        except integrity_rules.IntegrityRulesError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == rate_limit.KEY:
        try:
            value = rate_limit.normalize(value)
        except rate_limit.RateLimitError as e:
            raise EconomyAdminError(str(e)) from e
    elif key == referrals.KEY:
        try:
            value = referrals.normalize(value)
        except referrals.ReferralConfigError as e:
            raise EconomyAdminError(str(e)) from e
    baseline = False
    if key == achievement_rules.KEY:
        from app.services.economy import get_setting

        prev = achievement_rules.merged(await get_setting(session, key))
        try:
            value = achievement_rules.normalize(value, prev=prev)
        except achievement_rules.AchievementRulesError as e:
            raise EconomyAdminError(str(e)) from e
        # «засчитывать прошлое» выключили — фиксируем уже пройденные уровни без награды (services/achievements.py)
        baseline = prev["retroactive"] and not value["retroactive"]
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == key))
    payload = json.dumps(value, ensure_ascii=False)
    if row:
        row.value_json = payload
        if description is not None:
            row.description = description
    else:
        desc = description
        if desc is None and key in DEFAULTS:
            desc = DEFAULTS[key][1]
        session.add(EconomySetting(key=key, value_json=payload, description=desc))
    await session.flush()
    if key == rate_limit.KEY:
        rate_limit.invalidate_config_cache()
    if baseline:
        from app.services import achievements as achievements_svc

        await achievements_svc.snapshot_baseline(session)
    return SettingView(
        key=key,
        value=value,
        description=description
        if description is not None
        else (DEFAULTS[key][1] if key in DEFAULTS else None),
    )


async def bulk_set(session: AsyncSession, updates: dict[str, Any]) -> list[SettingView]:
    out: list[SettingView] = []
    for key, value in updates.items():
        out.append(await set_setting(session, key=key, value=value))
    return out


def _normalize_ton_payouts(v: dict) -> dict:
    """Выплаты TON: кошелёк выплат приводится к одной форме (UQ…), включить можно только с адресом."""
    from app.services.ton_wallet import WalletError, normalize_address

    if not isinstance(v, dict):
        raise EconomyAdminError("Настройки выплат должны быть объектом")
    out = dict(v)
    out.pop("network", None)  # сеть одна на всё — ton_wallet.network
    addr = str(out.get("payout_wallet") or "").strip()
    if addr:
        try:
            _, addr = normalize_address(addr)
        except WalletError as e:
            raise EconomyAdminError("Неверный адрес кошелька выплат") from e
    out["payout_wallet"] = addr
    out["enabled"] = bool(out.get("enabled", False))
    if out["enabled"] and not addr:
        raise EconomyAdminError("Сначала укажите кошелёк выплат")
    return out


def _normalize_ton_deposits(v: dict) -> dict:
    """Пополнение TON: адрес проекта приводится к одной форме (UQ…), включить можно только с адресом."""
    from decimal import Decimal, InvalidOperation

    from app.services.ton_wallet import WalletError, normalize_address

    if not isinstance(v, dict):
        raise EconomyAdminError("Настройки пополнения должны быть объектом")
    out = dict(v)
    out.pop("network", None)  # сеть одна на всё — берётся из ton_wallet.network
    addr = str(out.get("project_address") or "").strip()
    if addr:
        try:
            _, addr = normalize_address(addr)
        except WalletError as e:
            raise EconomyAdminError("Неверный адрес кошелька проекта") from e
    out["project_address"] = addr
    out["enabled"] = bool(out.get("enabled", False))
    if out["enabled"] and not addr:
        raise EconomyAdminError("Сначала укажите кошелёк проекта")
    try:
        min_ton = Decimal(str(out.get("min_ton", "0.1")))
    except (InvalidOperation, ValueError) as e:
        raise EconomyAdminError("Минимум пополнения — число") from e
    if not min_ton.is_finite() or min_ton <= 0:
        raise EconomyAdminError("Минимум пополнения должен быть больше 0")
    out["min_ton"] = str(min_ton)
    try:
        poll = int(out.get("poll_seconds", 15))
    except (TypeError, ValueError) as e:
        raise EconomyAdminError("Интервал опроса — целое число секунд") from e
    if not 5 <= poll <= 120:
        raise EconomyAdminError("Интервал опроса — от 5 до 120 секунд")
    out["poll_seconds"] = poll
    return out


def _normalize_arena(v: dict) -> dict:
    """«Арена»: флаг enabled (bool) и комиссия commission_bp (целые bp, 0…3000 = 0…30 %).

    Нет комиссии — 10 %. Лишние ключи отбрасываются. Новая комиссия — только для новых комнат.
    """
    if not isinstance(v, dict):
        raise EconomyAdminError("Настройки «Арены» должны быть объектом")
    enabled = v.get("enabled", False)
    if not isinstance(enabled, bool):
        raise EconomyAdminError("«Арена»: enabled — да/нет")
    bp = v.get("commission_bp", DEFAULT_COMMISSION_BPS)
    if isinstance(bp, bool) or not isinstance(bp, (int, float)) or bp != int(bp):
        raise EconomyAdminError("«Арена»: комиссия — целое число bp")
    bp = int(bp)
    if not MIN_COMMISSION_BPS <= bp <= MAX_COMMISSION_BPS:
        raise EconomyAdminError(
            f"«Арена»: комиссия — от {MIN_COMMISSION_BPS // 100} до {MAX_COMMISSION_BPS // 100} %"
        )
    return {"enabled": enabled, "commission_bp": bp}


def _normalize_ton_wallet(v: dict) -> dict:
    if not isinstance(v, dict):
        raise EconomyAdminError("Настройки кошелька должны быть объектом")
    net = v.get("network", "mainnet")
    if net not in ("mainnet", "testnet"):
        raise EconomyAdminError("Сеть должна быть mainnet или testnet")
    ttl = int(v.get("proof_ttl_minutes", 15))
    if not 1 <= ttl <= 30:
        raise EconomyAdminError("Срок подтверждения — от 1 до 30 минут")
    v["network"] = net
    v["proof_ttl_minutes"] = ttl
    return v


SETTING_CATALOG: list[dict[str, str]] = [
    {"key": "ton_deposits", "group": "ton", "label": "Пополнение TON"},
    {"key": "ton_payouts", "group": "ton", "label": "Выплаты TON"},
    {"key": "ton_wallet", "group": "ton", "label": "Кошелёк TON"},
    {"key": "arena", "group": "arena", "label": "«Арена»: включена, комиссия"},
    {"key": "upgrade_base_cost", "group": "miner_upgrade", "label": "Базовая цена усиления"},
    {"key": "upgrade_cost_scale", "group": "miner_upgrade", "label": "Надбавка цены за уровни"},
    {"key": "upgrade_type_weights", "group": "miner_upgrade", "label": "Веса колеса типа"},
    {"key": "upgrade_success_base_bp", "group": "miner_upgrade", "label": "Базовый шанс успеха (bp)"},
    {"key": "upgrade_success_decay_per_level_bp", "group": "miner_upgrade", "label": "Decay шанса за уровень"},
    {"key": "soft_caps", "group": "miner_upgrade", "label": "Soft-cap статов"},
    {"key": "focus_weight_bonus", "group": "miner_upgrade", "label": "Множитель Фокуса"},
    {"key": "success_boost_cap_bp", "group": "miner_upgrade", "label": "Потолок бонуса к успеху"},
    {"key": "miner_session_hours", "group": "miner", "label": "Базовая длительность цикла (ч)"},
    {"key": "miner_base_rate", "group": "miner", "label": "Базовая ставка TON/час"},
    {"key": "miner_power_mult", "group": "miner", "label": "Множитель Мощности"},
    {"key": "miner_capacity_mult", "group": "miner", "label": "Множитель Ёмкости"},
    {"key": "miner_luck_roll_bp", "group": "miner", "label": "Бросок Удачи при сборе"},
    {"key": "task_platform_commission_bp", "group": "tasks", "label": "Комиссия платформы (bp)"},
    {"key": "task_tariff", "group": "tasks", "label": "Тариф заданий"},
    {"key": "city_ads", "group": "city_ads", "label": "Реклама в городе"},
    {"key": "integrity_rules", "group": "integrity", "label": "Честность (теневой режим)"},
    {"key": "write_rate_limits", "group": "integrity", "label": "Ограничение частоты записи"},
    {"key": "achievements", "group": "achievements", "label": "Достижения: ступени и награды"},
    {"key": "min_withdraw_ton", "group": "withdraw", "label": "Мин. вывод TON"},
    {"key": "withdraw_limits", "group": "withdraw", "label": "Лимиты вывода"},
    {"key": "referral_reward", "group": "growth", "label": "Реферальная награда"},
    {"key": "daily_rewards", "group": "daily", "label": "Награды daily/streak"},
    {"key": "xp_per_level", "group": "progression", "label": "Кривая XP"},
    {"key": "prize_wheel", "group": "roulette", "label": "Колесо призов (веса/награды)"},
    {"key": "tower_prizes", "group": "tower", "label": "Призы топа «Башни»"},
    {"key": "level_prizes", "group": "ratings", "label": "Призы рейтинга по уровню"},
    {"key": "tasks_prizes", "group": "ratings", "label": "Призы топа исполнителей"},
    {"key": "friends_prizes", "group": "ratings", "label": "Призы топа друзей"},
    {"key": "friend_rule", "group": "ratings", "label": "Когда друг засчитывается"},
]
