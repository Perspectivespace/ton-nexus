"""Реферальная система: код ref_<user_id>, одноразовая привязка, прогресс и автовыдача.

Привязка только при создании учётки. Награда пригласившему — когда приглашённый
достигает target_level, через balance.credit в той же транзакции, что начисление XP.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.referral import ReferralReward
from app.models.user import User
from app.services import balance as balance_svc
from app.services.economy import get_setting
from app.services.levels import xp_needed

KEY = "referral_reward"
DEFAULT: dict[str, Any] = {"ton": "0.05", "target_level": 3}
REF_RE = re.compile(r"^ref_([1-9][0-9]*)$")
MAX_TON = Decimal("1000000")
MAX_TARGET_LEVEL = 1000
NANO_DIGITS = 9


class ReferralConfigError(ValueError):
    """Неверные значения настройки referral_reward."""


def parse_ref_code(raw: Any) -> int | None:
    """Достаёт внутренний user_id из ref_<id>. Иное — None."""
    if not isinstance(raw, str):
        return None
    m = REF_RE.fullmatch(raw.strip())
    if not m:
        return None
    return int(m.group(1))


def pick_ref_code(*candidates: Any) -> str | None:
    for raw in candidates:
        if parse_ref_code(raw) is not None:
            return str(raw).strip()
    return None


def _ton(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, AttributeError, ValueError) as e:
        raise ReferralConfigError("Реферальная награда: сумма должна быть числом") from e
    if not amount.is_finite():
        raise ReferralConfigError("Реферальная награда: сумма должна быть конечным числом")
    if amount < 0:
        raise ReferralConfigError("Реферальная награда: сумма не меньше 0")
    if amount > MAX_TON:
        raise ReferralConfigError("Реферальная награда: сумма не больше 1 000 000")
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -NANO_DIGITS:
        raise ReferralConfigError("Реферальная награда: не больше 9 знаков после запятой")
    return amount


def _target_level(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ReferralConfigError("Целевой уровень: целое число от 2")
    if isinstance(value, float) and value != int(value):
        raise ReferralConfigError("Целевой уровень: целое число от 2")
    if isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"[0-9]+", text):
            raise ReferralConfigError("Целевой уровень: целое число от 2")
        level = int(text)
    else:
        if isinstance(value, float):
            level = int(value)
        else:
            level = int(value)
    if level < 2:
        raise ReferralConfigError("Целевой уровень: целое число от 2")
    if level > MAX_TARGET_LEVEL:
        raise ReferralConfigError(f"Целевой уровень: не больше {MAX_TARGET_LEVEL}")
    return level


def normalize(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReferralConfigError("Реферальная награда: нужен объект")
    extra = set(value) - {"ton", "target_level"}
    if extra:
        raise ReferralConfigError(f"Реферальная награда: лишние поля {sorted(extra)}")
    ton = _ton(value.get("ton", DEFAULT["ton"]))
    level = _target_level(value.get("target_level", DEFAULT["target_level"]))
    return {"ton": format(ton, "f"), "target_level": level}


def merged(value: Any) -> dict[str, Any]:
    """Чтение: битые поля заменяются умолчанием, игра не падает."""
    out = dict(DEFAULT)
    if isinstance(value, dict):
        if "ton" in value:
            try:
                out["ton"] = format(_ton(value["ton"]), "f")
            except ReferralConfigError:
                pass
        if "target_level" in value:
            try:
                out["target_level"] = _target_level(value["target_level"])
            except ReferralConfigError:
                pass
    return out


async def load_config(session: AsyncSession) -> dict[str, Any]:
    try:
        raw = await get_setting(session, KEY)
    except (KeyError, ValueError):
        raw = DEFAULT
    return merged(raw)


def xp_to_reach(curve: dict, target_level: int) -> int:
    """Сколько XP нужно с уровня 1 и нулевого опыта, чтобы оказаться на target_level."""
    total = 0
    for level in range(1, max(int(target_level), 1)):
        need = xp_needed(curve, level)
        if need <= 0:
            break
        total += need
    return total


def xp_progress(curve: dict, *, level: int, xp: int, target_level: int) -> tuple[int, int, int]:
    """xp_current, xp_target, progress_pct (0..100) до порога target_level."""
    target = xp_to_reach(curve, target_level)
    if target <= 0:
        return 0, 0, 100 if int(level or 1) >= int(target_level) else 0
    if int(level or 1) >= int(target_level):
        return target, target, 100
    current = int(xp or 0)
    for done in range(1, int(level or 1)):
        current += xp_needed(curve, done)
    current = max(0, min(current, target))
    pct = int(current * 100 / target)
    return current, target, max(0, min(100, pct))


def ton_out(value: Any) -> str:
    amount = Decimal(str(value))
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def bot_username() -> str | None:
    raw = (getattr(settings, "telegram_bot_username", None) or "").strip().lstrip("@")
    return raw or None


def invite_url(ref_code: str) -> str | None:
    name = bot_username()
    if not name:
        return None
    return f"https://t.me/{name}?start={ref_code}"


def display_name(user: User) -> str:
    name = (user.first_name or user.username or "Игрок").strip() or "Игрок"
    return name[:64]


async def bind_new_user(session: AsyncSession, user: User, ref_code: str | None) -> None:
    """Одноразовая привязка только что созданного игрока. Ошибки кода вход не ломают."""
    if user.referred_by_id is not None:
        return
    inviter_id = parse_ref_code(ref_code)
    if inviter_id is None:
        return
    if inviter_id == user.id:
        return
    inviter = await session.get(User, inviter_id)
    if inviter is None:
        return
    user.referred_by_id = inviter.id
    await session.flush()


async def maybe_award(session: AsyncSession, invitee: User) -> ReferralReward | None:
    """Если приглашённый достиг target_level — один раз начислить награду пригласившему."""
    if session is None or getattr(invitee, "id", None) is None:
        return None
    if not getattr(invitee, "referred_by_id", None):
        return None

    cfg = await load_config(session)
    target_level = int(cfg["target_level"])
    amount = Decimal(str(cfg["ton"]))
    if int(invitee.level or 1) < target_level or amount <= 0:
        return None

    locked = await balance_svc.get_user_for_update(session, invitee.id)
    if not locked.referred_by_id or int(locked.level or 1) < target_level:
        return None
    existing = await session.scalar(select(ReferralReward.id).where(ReferralReward.invitee_id == locked.id))
    if existing:
        return None
    inviter = await session.get(User, int(locked.referred_by_id))
    if inviter is None:
        return None

    now = datetime.now(timezone.utc)
    reward = ReferralReward(
        inviter_id=inviter.id,
        invitee_id=locked.id,
        target_level=target_level,
        amount_ton=amount,
        awarded_at=now,
    )
    try:
        async with session.begin_nested():
            session.add(reward)
            await session.flush()
    except IntegrityError:
        return None

    await balance_svc.credit(
        session,
        user_id=inviter.id,
        amount=amount,
        balance_type="referral",
        description="Реферальная награда",
        reference_type="referral_reward",
        reference_id=reward.id,
    )
    return reward


async def summary_for(session: AsyncSession, user: User) -> dict[str, Any]:
    cfg = await load_config(session)
    try:
        curve = await get_setting(session, "xp_per_level")
    except (KeyError, ValueError):
        curve = {"base": 100, "growth": 1.35}
    if not isinstance(curve, dict):
        curve = {"base": 100, "growth": 1.35}

    ref_code = f"ref_{user.id}"
    invitees = (
        await session.scalars(select(User).where(User.referred_by_id == user.id).order_by(User.created_at.desc(), User.id.desc()))
    ).all()
    rewards = (
        await session.scalars(select(ReferralReward).where(ReferralReward.inviter_id == user.id))
    ).all()
    by_invitee = {row.invitee_id: row for row in rewards}

    items: list[dict[str, Any]] = []
    earned = Decimal("0")
    rewarded_count = 0
    for invitee in invitees:
        reward = by_invitee.get(invitee.id)
        current, target, pct = xp_progress(
            curve, level=int(invitee.level or 1), xp=int(invitee.xp or 0), target_level=int(cfg["target_level"])
        )
        if reward is not None:
            rewarded_count += 1
            earned += Decimal(reward.amount_ton)
            pct = 100
            current = target
            status = "rewarded"
            awarded_ton = ton_out(reward.amount_ton)
            awarded_at = reward.awarded_at.isoformat() if reward.awarded_at else None
        else:
            status = "in_progress"
            awarded_ton = None
            awarded_at = None
        invited_at = invitee.created_at.isoformat() if invitee.created_at else None
        items.append(
            {
                "id": invitee.id,
                "name": display_name(invitee),
                "username": invitee.username,
                "invited_at": invited_at,
                "level": int(invitee.level or 1),
                "xp": int(invitee.xp or 0),
                "progress_pct": pct,
                "xp_current": current,
                "xp_target": target,
                "status": status,
                "awarded_ton": awarded_ton,
                "awarded_at": awarded_at,
            }
        )

    total = len(invitees)
    return {
        "ref_code": ref_code,
        "bot_username": bot_username(),
        "invite_url": invite_url(ref_code),
        "reward_ton": ton_out(cfg["ton"]),
        "target_level": int(cfg["target_level"]),
        "total_invited": total,
        "rewarded_count": rewarded_count,
        "in_progress_count": total - rewarded_count,
        "total_earned_ton": ton_out(earned),
        "invitees": items,
    }
