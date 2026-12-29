"""Предпросмотр эффектов статов и шансов усиления. Только чтение: жетоны и баланс не трогает."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.miner import Miner
from app.models.user import User
from app.services.economy import get_setting
from app.services.miner import (
    UPGRADE_TYPES,
    _get_miner,
    _rate_params,
    cap_factor_at,
    cycle_hours_at,
    luck_range_bp,
    storage_cap_at,
    ton_per_hour_at,
)
from app.services.upgrade import (
    STAT_ATTR,
    UpgradeError,
    drop_chance_bp,
    preview_success_bp,
    resolve_upgrade_weights,
    stability_relief_bp,
)
from app.services.upgrade_cost import upgrade_cost


@dataclass
class StatPreview:
    key: str
    level: int
    cap: int
    at_cap: bool
    effect: dict
    next_effect: dict | None
    drop_chance_bp: int
    success_chance_bp: int


@dataclass
class UpgradePreview:
    upgrade_cost: Decimal
    focus_tokens: int
    block_tokens: int
    success_boost_bp: int
    expected_success_bp: int
    stats: list[StatPreview]


def _effect_for(
    key: str,
    *,
    power: int,
    capacity: int,
    acceleration: int,
    luck: int,
    stability: int,
    base_rate: Decimal,
    power_mult: Decimal,
    capacity_mult: Decimal,
    base_hours: float,
    luck_cfg: dict | None,
    decay: int,
    stability_cap: int,
) -> dict:
    if key == "power":
        return {"ton_per_hour": ton_per_hour_at(power, base_rate, power_mult)}
    if key == "capacity":
        return {
            "multiplier": cap_factor_at(capacity, capacity_mult),
            "ton_per_cycle": storage_cap_at(
                power=power,
                capacity=capacity,
                acceleration=acceleration,
                base_rate=base_rate,
                power_mult=power_mult,
                capacity_mult=capacity_mult,
                base_hours=base_hours,
            ),
        }
    if key == "acceleration":
        return {"cycle_hours": cycle_hours_at(acceleration, base_hours)}
    if key == "luck":
        lo, hi = luck_range_bp(luck, luck_cfg)
        return {"min_bp": lo, "max_bp": hi}
    if key == "stability":
        return {
            "relief_bp": stability_relief_bp(stability, decay, stability_cap),
            "effect_ceiling_level": int(stability_cap),
        }
    raise UpgradeError("invalid upgrade type")


def _levels_with(miner: Miner, key: str, level: int) -> dict[str, int]:
    levels = {t: int(getattr(miner, STAT_ATTR[t])) for t in UPGRADE_TYPES}
    levels[key] = level
    return levels


def expected_success_bp(weights: dict[str, float], success_by_type: dict[str, int]) -> int:
    total = sum(max(0.0, float(weights.get(k, 0.0))) for k in UPGRADE_TYPES)
    if total <= 0:
        return 0
    acc = 0.0
    for key in UPGRADE_TYPES:
        acc += max(0.0, float(weights.get(key, 0.0))) * int(success_by_type.get(key, 0))
    return int(round(acc / total))


async def get_upgrade_preview(
    session: AsyncSession,
    user: User,
    *,
    use_focus_on: str | None = None,
    block_type: str | None = None,
) -> UpgradePreview:
    miner = await _get_miner(session, user.id)
    if use_focus_on is not None and use_focus_on not in UPGRADE_TYPES:
        raise UpgradeError("invalid focus type")
    if block_type is not None and block_type not in UPGRADE_TYPES:
        raise UpgradeError("invalid block_type")

    caps = await get_setting(session, "soft_caps")
    base_hours = float((await get_setting(session, "miner_session_hours"))["hours"])
    rate, p_mult, c_mult = await _rate_params(session)
    luck_cfg = await get_setting(session, "miner_luck_roll_bp")
    decay = int((await get_setting(session, "upgrade_success_decay_per_level_bp"))["decay"])

    weights = await resolve_upgrade_weights(
        session, miner, use_focus_on=use_focus_on, block_type=block_type
    )
    chances = drop_chance_bp(weights)

    stats: list[StatPreview] = []
    success_by_type: dict[str, int] = {}
    for key in UPGRADE_TYPES:
        level = int(getattr(miner, STAT_ATTR[key]))
        cap = int(caps.get(key, 99))
        at_cap = level >= cap
        current = _levels_with(miner, key, level)
        effect = _effect_for(
            key,
            **current,
            base_rate=rate,
            power_mult=p_mult,
            capacity_mult=c_mult,
            base_hours=base_hours,
            luck_cfg=luck_cfg,
            decay=decay,
            stability_cap=int(caps.get("stability", 99)),
        )
        next_effect = None
        if not at_cap:
            nxt = _levels_with(miner, key, level + 1)
            next_effect = _effect_for(
                key,
                **nxt,
                base_rate=rate,
                power_mult=p_mult,
                capacity_mult=c_mult,
                base_hours=base_hours,
                luck_cfg=luck_cfg,
                decay=decay,
                stability_cap=int(caps.get("stability", 99)),
            )
        success_bp = await preview_success_bp(session, miner, key, user)
        success_by_type[key] = success_bp
        stats.append(
            StatPreview(
                key=key,
                level=level,
                cap=cap,
                at_cap=at_cap,
                effect=effect,
                next_effect=next_effect,
                drop_chance_bp=chances[key],
                success_chance_bp=success_bp,
            )
        )

    return UpgradePreview(
        upgrade_cost=await upgrade_cost(session, miner),
        focus_tokens=int(user.focus_tokens or 0),
        block_tokens=int(user.block_tokens or 0),
        success_boost_bp=int(user.success_boost_bp or 0),
        expected_success_bp=expected_success_bp(weights, success_by_type),
        stats=stats,
    )
