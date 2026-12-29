"""
Miner session — long cycles, capacity storage, claim anytime.

Lifecycle
---------
idle  → start → running (fills storage over time)
running → claim anytime (payout accrued; cycle continues if time left)
running → time ends → ready (storage full / frozen; no more farm)
ready → claim → idle (must start again to farm)

Upgrades
--------
power        → TON/hour rate
capacity     → +per_level (6%) TON per cycle for each level above 1: the storage grows AND fills
               at the same pace, so it is exactly full (100%) when the cycle ends
acceleration → LONGER cycle (hours), fewer check-ins
luck         → payout roll on claim, range from setting miner_luck_roll_bp (default −1%..+5%),
               scaled by luck level: full range at luck 26
stability    → used mainly in upgrade success; minor reliability
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import random

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.miner import Miner
from app.services import balance as balance_svc
from app.services.economy import dec, get_setting
from app.services.upgrade_cost import upgrade_cost

UPGRADE_TYPES = ("power", "capacity", "acceleration", "luck", "stability")


class MinerError(Exception):
    pass


class MinerBusyError(MinerError):
    pass


class MinerNotReadyError(MinerError):
    pass


@dataclass
class MinerView:
    power: int
    capacity: int
    acceleration: int
    luck: int
    stability: int
    status: str
    pending_reward: Decimal
    session_started_at: datetime | None
    session_ends_at: datetime | None
    estimated_reward: Decimal
    storage_cap: Decimal
    cycle_hours: float
    accrued_now: Decimal
    upgrade_cost: Decimal
    capacity_bonus_pct: float = 0.0
    luck_min_pct: float = 0.0
    luck_max_pct: float = 0.0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def _get_miner(session: AsyncSession, user_id: int) -> Miner:
    miner = await session.scalar(select(Miner).where(Miner.user_id == user_id))
    if not miner:
        raise MinerError("miner not found")
    return miner


async def lock_miner(session: AsyncSession, user_id: int) -> Miner:
    """Майнер под блокировкой со свежими значениями.

    Порядок блокировок везде один: сначала пользователь, потом майнер — так сбор и усиление
    одного игрока не могут заблокировать друг друга насмерть.
    """
    await balance_svc.get_user_for_update(session, user_id)
    miner = await session.scalar(
        select(Miner)
        .where(Miner.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not miner:
        raise MinerError("miner not found")
    return miner


async def _rate_params(session: AsyncSession) -> tuple[Decimal, Decimal, Decimal]:
    rate = dec((await get_setting(session, "miner_base_rate"))["ton_per_hour"])
    p_mult = dec((await get_setting(session, "miner_power_mult"))["per_level"])
    c_mult = dec((await get_setting(session, "miner_capacity_mult"))["per_level"])
    return rate, p_mult, c_mult


# Ускорение: +6% длительности цикла за уровень выше 1. В «Экономике» отдельной настройки нет.
ACCEL_PER_LEVEL = 0.06


def ton_per_hour_at(power: int, base_rate: Decimal, power_mult: Decimal) -> Decimal:
    factor = Decimal("1") + power_mult * Decimal(max(0, power - 1))
    return (base_rate * factor).quantize(Decimal("0.0000000001"))


def cycle_hours_at(acceleration: int, base_hours: float) -> float:
    """Acceleration INCREASES cycle length — fewer visits."""
    acc = max(1, acceleration)
    return base_hours * (1.0 + ACCEL_PER_LEVEL * (acc - 1))


def cap_factor_at(capacity: int, capacity_mult: Decimal) -> Decimal:
    """Ёмкость: множитель добычи за цикл, +capacity_mult за каждый уровень выше 1."""
    return Decimal("1") + capacity_mult * Decimal(max(0, capacity - 1))


def storage_cap_at(
    *,
    power: int,
    capacity: int,
    acceleration: int,
    base_rate: Decimal,
    power_mult: Decimal,
    capacity_mult: Decimal,
    base_hours: float,
) -> Decimal:
    rate = ton_per_hour_at(power, base_rate, power_mult)
    cycle_h = cycle_hours_at(acceleration, base_hours)
    full_cycle = rate * Decimal(str(cycle_h))
    return (full_cycle * cap_factor_at(capacity, capacity_mult)).quantize(Decimal("0.00000001"))


def _ton_per_hour(miner: Miner, base_rate: Decimal, power_mult: Decimal) -> Decimal:
    return ton_per_hour_at(miner.power, base_rate, power_mult)


def _cycle_hours(miner: Miner, base_hours: float) -> float:
    return cycle_hours_at(miner.acceleration, base_hours)


def _cap_factor(miner: Miner, capacity_mult: Decimal) -> Decimal:
    return cap_factor_at(miner.capacity, capacity_mult)


LUCK_FULL_BP = 500  # шкала как раньше: (удача − 1) × 20 bp, полный диапазон с 26-го уровня


def luck_range_bp(luck: int, cfg: dict | None) -> tuple[int, int]:
    """Диапазон броска Удачи при сборе, bp: границы из настройки × доля уровня."""
    cfg = cfg or {}
    lo_set = int(cfg.get("min_bp", -100))
    hi_set = int(cfg.get("max_bp", 500))
    scale = Decimal(min(LUCK_FULL_BP, max(0, (luck - 1) * 20))) / Decimal(LUCK_FULL_BP)
    lo = int((Decimal(lo_set) * scale).to_integral_value())
    hi = int((Decimal(hi_set) * scale).to_integral_value())
    return min(lo, hi), max(lo, hi)


def _storage_cap(
    miner: Miner,
    base_rate: Decimal,
    power_mult: Decimal,
    capacity_mult: Decimal,
    cycle_hours: float,
) -> Decimal:
    rate = _ton_per_hour(miner, base_rate, power_mult)
    full_cycle = rate * Decimal(str(cycle_hours))
    return (full_cycle * _cap_factor(miner, capacity_mult)).quantize(Decimal("0.00000001"))


def _accrued(
    miner: Miner,
    *,
    now: datetime,
    base_rate: Decimal,
    power_mult: Decimal,
    capacity_mult: Decimal,
    base_hours: float,
) -> Decimal:
    if miner.status not in ("running", "ready"):
        return Decimal("0")

    started = _aware(miner.session_started_at)
    ends = _aware(miner.session_ends_at)
    if not started:
        return Decimal(miner.pending_reward or 0)

    cycle_h = _cycle_hours(miner, base_hours)
    cap = _storage_cap(miner, base_rate, power_mult, capacity_mult, cycle_h)
    rate = _ton_per_hour(miner, base_rate, power_mult)

    if miner.status == "ready":
        frozen = Decimal(miner.pending_reward or 0)
        if frozen > 0:
            return min(cap, frozen)
        return cap

    effective_end = min(now, ends) if ends else now
    elapsed_h = max(0.0, (effective_end - started).total_seconds() / 3600.0)
    # Ёмкость ускоряет наполнение в той же доле, что и размер хранилища → к концу цикла ровно 100%.
    raw = rate * _cap_factor(miner, capacity_mult) * Decimal(str(elapsed_h))
    return min(cap, raw).quantize(Decimal("0.00000001"))


async def sync_status(session: AsyncSession, miner: Miner) -> Miner:
    """Cycle ended → ready, stop farming until claim + restart."""
    if miner.status != "running" or not miner.session_ends_at:
        return miner

    now = _utcnow()
    ends = _aware(miner.session_ends_at)
    if ends and now >= ends:
        base_hours = float((await get_setting(session, "miner_session_hours"))["hours"])
        rate, p_mult, c_mult = await _rate_params(session)
        accrued = _accrued(
            miner,
            now=ends,
            base_rate=rate,
            power_mult=p_mult,
            capacity_mult=c_mult,
            base_hours=base_hours,
        )
        cycle_h = _cycle_hours(miner, base_hours)
        cap = _storage_cap(miner, rate, p_mult, c_mult, cycle_h)
        miner.pending_reward = min(cap, accrued)
        miner.status = "ready"
        await session.flush()
    return miner


async def get_miner_view(session: AsyncSession, user_id: int) -> MinerView:
    miner = await _get_miner(session, user_id)
    await sync_status(session, miner)

    base_hours = float((await get_setting(session, "miner_session_hours"))["hours"])
    rate, p_mult, c_mult = await _rate_params(session)
    cycle_h = _cycle_hours(miner, base_hours)
    cap = _storage_cap(miner, rate, p_mult, c_mult, cycle_h)
    now = _utcnow()
    accrued = _accrued(
        miner,
        now=now,
        base_rate=rate,
        power_mult=p_mult,
        capacity_mult=c_mult,
        base_hours=base_hours,
    )
    if miner.status == "idle":
        accrued = Decimal("0")
    lo, hi = luck_range_bp(miner.luck, await get_setting(session, "miner_luck_roll_bp"))

    return MinerView(
        power=miner.power,
        capacity=miner.capacity,
        acceleration=miner.acceleration,
        luck=miner.luck,
        stability=miner.stability,
        status=miner.status,
        pending_reward=Decimal(miner.pending_reward or 0),
        session_started_at=miner.session_started_at,
        session_ends_at=miner.session_ends_at,
        estimated_reward=cap,
        storage_cap=cap,
        cycle_hours=cycle_h,
        accrued_now=accrued,
        upgrade_cost=await upgrade_cost(session, miner),
        capacity_bonus_pct=float((_cap_factor(miner, c_mult) - 1) * 100),
        luck_min_pct=lo / 100,
        luck_max_pct=hi / 100,
    )


async def start_session(session: AsyncSession, user_id: int) -> MinerView:
    miner = await lock_miner(session, user_id)
    await sync_status(session, miner)

    if miner.status == "running":
        raise MinerBusyError("session already running")
    if miner.status == "ready":
        raise MinerBusyError("storage full — claim before starting a new cycle")

    base_hours = float((await get_setting(session, "miner_session_hours"))["hours"])
    cycle_h = _cycle_hours(miner, base_hours)
    now = _utcnow()

    miner.status = "running"
    miner.session_started_at = now
    miner.session_ends_at = now + timedelta(hours=cycle_h)
    miner.pending_reward = Decimal("0")
    await session.flush()
    return await get_miner_view(session, user_id)


async def claim(session: AsyncSession, user_id: int) -> tuple[MinerView, Decimal]:
    """Claim while running (partial) or ready (frozen)."""
    miner = await lock_miner(session, user_id)
    await sync_status(session, miner)

    if miner.status not in ("running", "ready"):
        raise MinerNotReadyError(f"status is {miner.status}, nothing to claim")

    base_hours = float((await get_setting(session, "miner_session_hours"))["hours"])
    rate, p_mult, c_mult = await _rate_params(session)
    now = _utcnow()
    amount = _accrued(
        miner,
        now=now,
        base_rate=rate,
        power_mult=p_mult,
        capacity_mult=c_mult,
        base_hours=base_hours,
    )

    if amount > 0:
        lo, hi = luck_range_bp(miner.luck, await get_setting(session, "miner_luck_roll_bp"))
        if lo or hi:
            factor = Decimal("1") + Decimal(random.randint(lo, hi)) / Decimal(10000)
            amount = (amount * factor).quantize(Decimal("0.00000001"))
            if amount < 0:
                amount = Decimal("0")

        if amount > 0:
            await balance_svc.credit(
                session,
                user_id=user_id,
                amount=amount,
                balance_type="miner",
                description="Сбор майнера",
                reference_type="miner",
                reference_id=miner.id,
            )

    if miner.status == "ready":
        miner.status = "idle"
        miner.pending_reward = Decimal("0")
        miner.session_started_at = None
        miner.session_ends_at = None
    else:
        miner.pending_reward = Decimal("0")
        miner.session_started_at = now

    await session.flush()
    view = await get_miner_view(session, user_id)
    return view, amount
