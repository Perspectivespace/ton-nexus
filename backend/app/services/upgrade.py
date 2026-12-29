"""Double-wheel upgrade: type → success; fail = 100% burn."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.miner import Miner, MinerUpgradeLog
from app.models.user import User
from app.services import balance as balance_svc
from app.services.economy import get_setting
from app.services.miner import UPGRADE_TYPES, MinerBusyError, MinerError, sync_status
from app.services.upgrade_cost import upgrade_cost

STAT_ATTR = {
    "power": "power",
    "capacity": "capacity",
    "acceleration": "acceleration",
    "luck": "luck",
    "stability": "stability",
}


class UpgradeError(MinerError):
    pass


class SoftCapError(UpgradeError):
    pass


@dataclass
class UpgradeResult:
    upgrade_type: str
    cost: Decimal
    success_chance_bp: int
    success: bool
    new_level: int | None
    used_focus: bool
    used_block_type: str | None
    burned: bool


def _weighted_choice(weights: dict[str, float]) -> str:
    items = [(k, max(0.0, float(v))) for k, v in weights.items() if v > 0]
    if not items:
        raise UpgradeError("no upgrade types available")
    total = sum(w for _, w in items)
    r = random.uniform(0, total)
    upto = 0.0
    for key, w in items:
        upto += w
        if r <= upto:
            return key
    return items[-1][0]


def stability_relief_bp(stability: int, decay: int, stability_cap: int) -> int:
    """Максимум decay//2, равномерно по уровням 1..потолок. Округление вниз, в bp."""
    max_relief = max(0, decay // 2)
    span = int(stability_cap) - 1
    if span <= 0 or max_relief <= 0:
        return 0
    steps = max(0, int(stability) - 1)
    return min(max_relief, max_relief * steps // span)


def success_chance_bp(
    *,
    base: int,
    floor: int,
    decay: int,
    stat_level: int,
    stability: int,
    stability_cap: int,
    success_boost_bp: int,
) -> int:
    relief = stability_relief_bp(stability, decay, stability_cap)
    effective_decay = max(0, decay - relief)
    bp = base - effective_decay * (stat_level - 1) + int(success_boost_bp or 0)
    return max(floor, min(9500, bp))


async def preview_success_bp(
    session: AsyncSession, miner: Miner, upgrade_type: str, user: User
) -> int:
    conf = await get_setting(session, "upgrade_success_base_bp")
    decay = int((await get_setting(session, "upgrade_success_decay_per_level_bp"))["decay"])
    caps = await get_setting(session, "soft_caps")
    return success_chance_bp(
        base=int(conf["base"]),
        floor=int(conf["min"]),
        decay=decay,
        stat_level=getattr(miner, STAT_ATTR[upgrade_type]),
        stability=miner.stability,
        stability_cap=int(caps.get("stability", 99)),
        success_boost_bp=int(user.success_boost_bp or 0),
    )


async def resolve_upgrade_weights(
    session: AsyncSession,
    miner: Miner,
    *,
    use_focus_on: str | None = None,
    block_type: str | None = None,
) -> dict[str, float]:
    """Веса колеса типа: настройки, Запрет, Фокус, обнуление статов на потолке."""
    weights = dict((await get_setting(session, "upgrade_type_weights")))
    weights = {k: float(v) for k, v in weights.items() if k in UPGRADE_TYPES}

    if block_type:
        if block_type not in UPGRADE_TYPES:
            raise UpgradeError("invalid block_type")
        weights.pop(block_type, None)

    if use_focus_on:
        if use_focus_on not in UPGRADE_TYPES:
            raise UpgradeError("invalid focus type")
        if use_focus_on in weights:
            mult = float((await get_setting(session, "focus_weight_bonus"))["multiplier"])
            weights[use_focus_on] = weights[use_focus_on] * mult

    caps = await get_setting(session, "soft_caps")
    for t in list(weights.keys()):
        level = getattr(miner, STAT_ATTR[t])
        cap = int(caps.get(t, 99))
        if level >= cap:
            weights[t] = 0
    return weights


def drop_chance_bp(weights: dict[str, float]) -> dict[str, int]:
    """Шансы выпадения в bp; при ненулевой сумме весов сумма шансов = 10000."""
    out = {k: 0 for k in UPGRADE_TYPES}
    positive = {k: max(0.0, float(weights.get(k, 0.0))) for k in UPGRADE_TYPES}
    total = sum(positive.values())
    if total <= 0:
        return out
    raw = {k: positive[k] / total * 10000 for k in UPGRADE_TYPES}
    rounded = {k: int(round(raw[k])) for k in UPGRADE_TYPES}
    drift = 10000 - sum(rounded.values())
    if drift != 0:
        key = max(UPGRADE_TYPES, key=lambda k: (rounded[k], raw[k], k))
        rounded[key] += drift
    return rounded


async def attempt_upgrade(
    session: AsyncSession,
    *,
    user_id: int,
    use_focus_on: str | None = None,
    block_type: str | None = None,
) -> UpgradeResult:
    user = await balance_svc.get_user_for_update(session, user_id)
    miner = await session.scalar(
        select(Miner)
        .where(Miner.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not miner:
        raise MinerError("miner not found")
    await sync_status(session, miner)

    if miner.status == "running":
        raise MinerBusyError("cannot upgrade during active session")

    cost = await upgrade_cost(session, miner)

    used_focus = False
    used_block = None

    if block_type:
        if block_type not in UPGRADE_TYPES:
            raise UpgradeError("invalid block_type")
        if user.block_tokens < 1:
            raise UpgradeError("no block tokens")
        user.block_tokens -= 1
        used_block = block_type

    if use_focus_on:
        if use_focus_on not in UPGRADE_TYPES:
            raise UpgradeError("invalid focus type")
        if user.focus_tokens < 1:
            raise UpgradeError("no focus tokens")
        user.focus_tokens -= 1
        used_focus = True

    weights = await resolve_upgrade_weights(
        session, miner, use_focus_on=use_focus_on, block_type=block_type
    )

    if sum(weights.values()) <= 0:
        raise SoftCapError("all stats at soft-cap")

    await balance_svc.debit(
        session,
        user_id=user_id,
        amount=cost,
        balance_type="upgrade_burn",
        description="Попытка усиления майнера",
        reference_type="miner",
        reference_id=miner.id,
    )

    upgrade_type = _weighted_choice(weights)
    chance_bp = await preview_success_bp(session, miner, upgrade_type, user)
    used_boost_bp = int(user.success_boost_bp or 0)
    # Бонус с колеса — на одну попытку: тратится целиком при успехе и при неудаче.
    user.success_boost_bp = 0
    roll = random.randint(1, 10000)
    success = roll <= chance_bp

    new_level = None
    if success:
        attr = STAT_ATTR[upgrade_type]
        setattr(miner, attr, getattr(miner, attr) + 1)
        new_level = getattr(miner, attr)

    session.add(
        MinerUpgradeLog(
            miner_id=miner.id,
            user_id=user_id,
            cost=cost,
            upgrade_type=upgrade_type,
            success_chance_bp=chance_bp,
            rolled_success=success,
            used_focus=used_focus,
            used_block_type=used_block,
            meta=json.dumps({"roll": roll, "boost_bp": used_boost_bp}, ensure_ascii=False),
        )
    )
    await session.flush()
    if success:
        # достижения: ветка «уровень майнера»; ошибка не мешает усилению
        from app.services import achievements as achievements_svc

        await achievements_svc.safe_check(session, user_id)

    return UpgradeResult(
        upgrade_type=upgrade_type,
        cost=cost,
        success_chance_bp=chance_bp,
        success=success,
        new_level=new_level,
        used_focus=used_focus,
        used_block_type=used_block,
        burned=not success,
    )
