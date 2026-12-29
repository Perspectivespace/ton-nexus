"""Miner + upgrade HTTP API."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import miner as miner_svc
from app.services import miner_preview as preview_svc
from app.services import upgrade as upgrade_svc
from app.services.users import ensure_miner
from app.services.balance import InsufficientBalanceError
from app.services.miner import MinerBusyError, MinerError, MinerNotReadyError
from app.services.upgrade import SoftCapError, UpgradeError

router = APIRouter(prefix="/miner", tags=["miner"])


class MinerOut(BaseModel):
    power: int
    capacity: int
    acceleration: int
    luck: int
    stability: int
    status: str
    pending_reward: Decimal
    estimated_reward: Decimal
    storage_cap: Decimal
    cycle_hours: float
    accrued_now: Decimal
    session_started_at: str | None = None
    session_ends_at: str | None = None
    upgrade_cost: Decimal = Field(description="Стоимость следующего прогона усиления, TON")
    capacity_bonus_pct: float = Field(default=0.0, description="Ёмкость: прибавка к добыче за цикл, %")
    luck_min_pct: float = Field(default=0.0, description="Удача: нижняя граница броска при сборе, %")
    luck_max_pct: float = Field(default=0.0, description="Удача: верхняя граница броска при сборе, %")


class ClaimOut(BaseModel):
    miner: MinerOut
    claimed: Decimal


class UpgradeBody(BaseModel):
    use_focus_on: str | None = Field(default=None, description="power|capacity|...")
    block_type: str | None = Field(default=None, description="exclude type for this roll")


class UpgradeOut(BaseModel):
    upgrade_type: str
    cost: Decimal
    success_chance_bp: int
    success: bool
    new_level: int | None
    used_focus: bool
    used_block_type: str | None
    burned: bool


class StatPreviewOut(BaseModel):
    key: str
    level: int
    cap: int
    at_cap: bool
    effect: dict
    next_effect: dict | None
    drop_chance_bp: int
    success_chance_bp: int


class UpgradePreviewOut(BaseModel):
    upgrade_cost: Decimal
    focus_tokens: int
    block_tokens: int
    success_boost_bp: int
    expected_success_bp: int
    stats: list[StatPreviewOut]


def _effect_json(effect: dict | None) -> dict | None:
    if effect is None:
        return None
    out = {}
    for key, value in effect.items():
        out[key] = str(value) if isinstance(value, Decimal) else value
    return out


def _miner_out(v: miner_svc.MinerView) -> MinerOut:
    return MinerOut(
        power=v.power,
        capacity=v.capacity,
        acceleration=v.acceleration,
        luck=v.luck,
        stability=v.stability,
        status=v.status,
        pending_reward=v.pending_reward,
        estimated_reward=v.estimated_reward,
        storage_cap=v.storage_cap,
        cycle_hours=v.cycle_hours,
        accrued_now=v.accrued_now,
        session_started_at=v.session_started_at.isoformat() if v.session_started_at else None,
        session_ends_at=v.session_ends_at.isoformat() if v.session_ends_at else None,
        upgrade_cost=v.upgrade_cost,
        capacity_bonus_pct=v.capacity_bonus_pct,
        luck_min_pct=v.luck_min_pct,
        luck_max_pct=v.luck_max_pct,
    )


@router.get("", response_model=MinerOut)
async def get_miner(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await ensure_miner(db, user.id)
    view = await miner_svc.get_miner_view(db, user.id)
    await db.commit()
    return _miner_out(view)


@router.get("/upgrade-preview", response_model=UpgradePreviewOut)
async def get_upgrade_preview(
    use_focus_on: str | None = Query(default=None, description="power|capacity|..."),
    block_type: str | None = Query(default=None, description="exclude type for this roll"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await ensure_miner(db, user.id)
    try:
        preview = await preview_svc.get_upgrade_preview(
            db,
            user,
            use_focus_on=use_focus_on or None,
            block_type=block_type or None,
        )
        await db.commit()
        return UpgradePreviewOut(
            upgrade_cost=preview.upgrade_cost,
            focus_tokens=preview.focus_tokens,
            block_tokens=preview.block_tokens,
            success_boost_bp=preview.success_boost_bp,
            expected_success_bp=preview.expected_success_bp,
            stats=[
                StatPreviewOut(
                    key=s.key,
                    level=s.level,
                    cap=s.cap,
                    at_cap=s.at_cap,
                    effect=_effect_json(s.effect) or {},
                    next_effect=_effect_json(s.next_effect),
                    drop_chance_bp=s.drop_chance_bp,
                    success_chance_bp=s.success_chance_bp,
                )
                for s in preview.stats
            ],
        )
    except (UpgradeError, MinerError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/start", response_model=MinerOut)
async def start_miner(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        view = await miner_svc.start_session(db, user.id)
        await db.commit()
        return _miner_out(view)
    except MinerBusyError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except MinerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/claim", response_model=ClaimOut)
async def claim_miner(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        view, amount = await miner_svc.claim(db, user.id)
        await db.commit()
        return ClaimOut(miner=_miner_out(view), claimed=amount)
    except MinerNotReadyError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except MinerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/upgrade", response_model=UpgradeOut)
async def upgrade_miner(
    body: UpgradeBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await upgrade_svc.attempt_upgrade(
            db,
            user_id=user.id,
            use_focus_on=body.use_focus_on,
            block_type=body.block_type,
        )
        await db.commit()
        return UpgradeOut(
            upgrade_type=result.upgrade_type,
            cost=result.cost,
            success_chance_bp=result.success_chance_bp,
            success=result.success,
            new_level=result.new_level,
            used_focus=result.used_focus,
            used_block_type=result.used_block_type,
            burned=result.burned,
        )
    except InsufficientBalanceError as e:
        raise HTTPException(status_code=402, detail=str(e)) from e
    except SoftCapError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except MinerBusyError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except (UpgradeError, MinerError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
