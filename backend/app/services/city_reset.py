"""Полный сброс города: игровой прогресс и балансы с нуля, учётки и настройки остаются.

Одна транзакция. Балансы обнуляются вместе с журналом balance_history, чтобы инвариант
«баланс = сумма проводок» сохранился (пустой журнал и нулевой баланс). Проводки через
balance.credit/debit здесь не пишем: весь леджер стирается целиком.
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.achievement import AchievementAward
from app.models.arena import ArenaEntry, ArenaMatch, ArenaRoom, ArenaTurn
from app.models.balance import BalanceHistory
from app.models.city_ad import CityAd, CityAdDay, CityAdEvent, CityAdImage
from app.models.client_error import ClientError
from app.models.deposit import TonDeposit
from app.models.integrity import IntegrityEvent
from app.models.miner import Miner, MinerUpgradeLog
from app.models.promo import DailyCheckIn, PromoCode, PromoRedemption
from app.models.referral import ReferralReward
from app.models.secret_promo import PromoFailedAttempt, SecretPromoAppearance, SecretPromoCampaign, SecretPromoClaim
from app.models.support_ticket import SupportTicket
from app.models.task import Task, TaskOwnerAction, TaskProof, TaskPurchase, TaskSubmission
from app.models.task_report import TaskReport
from app.models.tower import TowerDailyAttempts, TowerGame, TowerMonth, TowerMonthlyBest, TowerMonthResult
from app.models.user import User
from app.models.wallet import TonProofNonce, UserWallet
from app.models.withdraw import WithdrawRequest
from app.models.xp_event import XpEvent
from app.services import city_pause as city_pause_svc
from app.services import integrity as integrity_svc
from app.services import integrity_rules
from app.services import launch_checklist as checklist_svc
from app.services.task_proofs import _path as proof_path

logger = logging.getLogger(__name__)

PHRASE = "СБРОСИТЬ ГОРОД"
PAUSE_REASON = "Перезапуск города перед стартом"

KEEP = (
    "Учётные записи игроков и роли команды",
    "Журнал смены ролей",
    "Тикеты поддержки",
    "Текущие настройки экономики",
    "Привязанные TON-кошельки",
    "Каталог рекламных мест города",
    "История обновлений (релизы)",
)
WIPE = (
    "Балансы TON и история операций, пополнения и выводы",
    "Уровень, опыт, ежедневные награды, фокус и усиления",
    "Майнер: статы, сессии, сборы и попытки усиления",
    "Достижения и «Честность»",
    "История арены, башни и колеса",
    "Задания, выполнения, жалобы и скриншоты",
    "Купленная реклама в городе",
    "Промокоды и секретные промо",
    "Реферальные связи и награды",
    "Ошибки клиента",
)

_reset_lock = asyncio.Lock()


class CityResetError(ValueError):
    """Отказ в сбросе: фраза или подтверждение."""


async def _count(session: AsyncSession, model) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def preview(session: AsyncSession) -> dict[str, Any]:
    users = await _count(session, User)
    nonzero = int(
        await session.scalar(select(func.count()).select_from(User).where(User.balance != 0)) or 0
    )
    games = (await _count(session, ArenaRoom)) + (await _count(session, TowerGame))
    wheel = int(
        await session.scalar(
            select(func.count()).select_from(BalanceHistory).where(BalanceHistory.balance_type == "prize_wheel")
        )
        or 0
    )
    return {
        "phrase": PHRASE,
        "keep": list(KEEP),
        "wipe": list(WIPE),
        "summary": {
            "users": users,
            "nonzero_balances": nonzero,
            "tasks": await _count(session, Task),
            "games": games,
            "wheel_ops": wheel,
            "deposits": await _count(session, TonDeposit),
            "withdraws": await _count(session, WithdrawRequest),
            "promos": await _count(session, PromoCode),
            "ads": await _count(session, CityAd),
            "tickets": await _count(session, SupportTicket),
            "wallets": int(
                await session.scalar(
                    select(func.count()).select_from(UserWallet).where(UserWallet.unlinked_at.is_(None))
                )
                or 0
            ),
            "client_errors": await _count(session, ClientError),
        },
    }


def confirm_or_raise(*, phrase: Any, confirmed: Any) -> None:
    if confirmed is not True:
        raise CityResetError("Нужно подтвердить, что отменить это действие нельзя")
    if not isinstance(phrase, str) or phrase.strip() != PHRASE:
        raise CityResetError("Контрольная фраза не совпадает")


async def _wipe(session: AsyncSession, model) -> None:
    await session.execute(delete(model))


async def _proof_files(session: AsyncSession) -> list[str]:
    rows = (await session.scalars(select(TaskProof.filename))).all()
    return [name for name in rows if isinstance(name, str) and name]


def _unlink_proofs(names: list[str]) -> None:
    for name in names:
        try:
            proof_path(name).unlink(missing_ok=True)
        except Exception:
            logger.warning("[city-reset] не удалось удалить скриншот задания", exc_info=True)


async def execute(session: AsyncSession, *, user_id: int, phrase: Any, confirmed: Any) -> dict[str, Any]:
    confirm_or_raise(phrase=phrase, confirmed=confirmed)
    async with _reset_lock:
        files = await _proof_files(session)
        rules = await integrity_svc.load_rules(session)
        start = int(rules.get("start", integrity_rules.DEFAULT["start"]))
        tier = integrity_rules.tier_for(start, rules.get("tiers") or integrity_rules.DEFAULT["tiers"])

        # Дочерние таблицы — раньше родительских, иначе Postgres не даст удалить.
        await _wipe(session, TowerMonthResult)
        await _wipe(session, TowerMonthlyBest)
        await _wipe(session, TowerGame)
        await _wipe(session, TowerDailyAttempts)
        await _wipe(session, TowerMonth)

        await _wipe(session, ArenaTurn)
        await _wipe(session, ArenaMatch)
        await _wipe(session, ArenaEntry)
        await _wipe(session, ArenaRoom)

        await _wipe(session, TaskReport)
        await _wipe(session, TaskProof)
        await _wipe(session, TaskSubmission)
        await _wipe(session, TaskPurchase)
        await _wipe(session, TaskOwnerAction)
        await _wipe(session, Task)

        await _wipe(session, CityAdEvent)
        await _wipe(session, CityAdDay)
        await _wipe(session, CityAdImage)
        await _wipe(session, CityAd)

        await _wipe(session, SecretPromoClaim)
        await _wipe(session, SecretPromoAppearance)
        await _wipe(session, PromoFailedAttempt)
        await _wipe(session, SecretPromoCampaign)
        await _wipe(session, PromoRedemption)
        await _wipe(session, PromoCode)

        await _wipe(session, AchievementAward)
        await _wipe(session, IntegrityEvent)
        await _wipe(session, ReferralReward)
        await _wipe(session, XpEvent)
        await _wipe(session, DailyCheckIn)
        await _wipe(session, MinerUpgradeLog)

        await session.execute(
            update(Miner).values(
                power=1,
                capacity=1,
                acceleration=1,
                luck=1,
                stability=1,
                status="idle",
                session_started_at=None,
                session_ends_at=None,
                pending_reward=Decimal("0"),
            )
        )

        await _wipe(session, WithdrawRequest)
        await _wipe(session, TonDeposit)
        await _wipe(session, BalanceHistory)
        await _wipe(session, ClientError)
        await _wipe(session, TonProofNonce)

        await session.execute(
            update(User).values(
                balance=Decimal("0"),
                xp=0,
                level=1,
                focus_tokens=0,
                block_tokens=0,
                success_boost_bp=0,
                ach_pin=None,
                referred_by_id=None,
                integrity=start,
                integrity_tier=tier,
                integrity_updated_at=None,
            )
        )

        pause = await city_pause_svc.save(
            session,
            paused=True,
            reason=PAUSE_REASON,
            user_id=user_id,
        )
        checklist = await checklist_svc.activate(session, user_id=user_id)
        await session.flush()

        leftover = int(
            await session.scalar(select(func.count()).select_from(User).where(User.balance != 0)) or 0
        )
        history_left = await _count(session, BalanceHistory)
        if leftover or history_left:
            raise RuntimeError("инвариант балансов нарушен после сброса")

        _unlink_proofs(files)
        return {
            "ok": True,
            "city_paused": True,
            "reason": pause.get("reason") or PAUSE_REASON,
            "checklist_active": bool(checklist.get("active")),
            "reset_at": checklist.get("reset_at"),
        }
