"""Current user profile."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.api.deps import get_current_user
from app.core.i18n import SUPPORTED, normalize, user_lang
from app.db.session import get_db
from app.models.miner import Miner
from app.models.user import User
from app.services import city_pause as city_pause_svc
from app.services import onboarding as onb
from app.services.roles import can_deploy, is_deployer, is_platform_owner

router = APIRouter(prefix="/me", tags=["me"])


class MinerOut(BaseModel):
    power: int
    capacity: int
    acceleration: int
    luck: int
    stability: int
    status: str
    pending_reward: Decimal

    model_config = {"from_attributes": True}


class OnboardingOut(BaseModel):
    intro_done: bool
    hints: list[str]
    owner_tour_done: bool = False


class MeOut(BaseModel):
    id: int
    telegram_id: int
    username: str | None
    first_name: str | None
    balance: Decimal
    xp: int
    level: int
    focus_tokens: int
    block_tokens: int
    success_boost_bp: int
    is_ambassador: bool
    is_admin: bool
    is_owner: bool
    is_deployer: bool = False
    can_deploy: bool = False
    # язык приложения: выбор в Профиле или язык Telegram; lang_chosen — выбран ли вручную
    lang: str = "en"
    lang_chosen: bool = False
    # знакомство: пройдены ли вводные экраны и какие подсказки разделов уже показаны
    onboarding: "OnboardingOut | None" = None
    miner: MinerOut | None
    # пауза города: фронт сразу понимает, показывать ли заглушку
    city_paused: bool = False
    city_pause_reason: str = ""

    model_config = {"from_attributes": True}


@router.get("", response_model=MeOut)
async def me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    miner = await db.scalar(select(Miner).where(Miner.user_id == user.id))
    pause = await city_pause_svc.load(db)
    return MeOut(
        id=user.id,
        telegram_id=user.telegram_id,
        username=user.username,
        first_name=user.first_name,
        balance=user.balance,
        xp=user.xp,
        level=user.level,
        focus_tokens=user.focus_tokens,
        block_tokens=user.block_tokens,
        success_boost_bp=user.success_boost_bp,
        is_ambassador=user.is_ambassador,
        is_admin=bool(getattr(user, "is_admin", False)),
        is_owner=is_platform_owner(user),
        is_deployer=is_deployer(user),
        can_deploy=can_deploy(user),
        lang=user_lang(user),
        lang_chosen=normalize(user.lang) is not None,
        onboarding=OnboardingOut(**onb.state(user)),
        miner=MinerOut.model_validate(miner) if miner else None,
        city_paused=bool(pause.get("paused")),
        city_pause_reason=str(pause.get("reason") or ""),
    )


class LangIn(BaseModel):
    lang: str


class LangOut(BaseModel):
    lang: str
    lang_chosen: bool


@router.put("/lang", response_model=LangOut)
async def set_lang(
    body: LangIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Переключатель «Язык / Language» в Профиле: выбор хранится у игрока и действует на всех устройствах."""
    lang = normalize(body.lang)
    if lang is None:
        raise HTTPException(status_code=400, detail={"code": "bad_lang", "supported": list(SUPPORTED)})
    user.lang = lang
    await db.commit()
    return LangOut(lang=lang, lang_chosen=True)


class OnboardingIn(BaseModel):
    intro_done: bool | None = None
    hint: str | None = None
    reset: bool = False
    owner_tour_done: bool | None = None


@router.put("/onboarding", response_model=OnboardingOut)
async def set_onboarding(
    body: OnboardingIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Знакомство: отметить вводные экраны / подсказку раздела показанными или начать заново (Профиль → Настройки)."""
    try:
        out = onb.apply(
            user,
            intro_done=body.intro_done,
            hint=body.hint,
            reset=body.reset,
            owner_tour_done=body.owner_tour_done,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"code": "bad_hint", "supported": list(onb.HINTS)}) from e
    await db.commit()
    return OnboardingOut(**out)
