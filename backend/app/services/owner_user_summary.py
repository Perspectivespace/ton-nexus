"""Сводка игрока для владельца: шапка, сверка журнала, источники дохода, сигналы.

Только чтение. Деньги не двигает. Сигналы только подсвечивают, без автоблокировок.
Пороги — константы ниже. Совпадение кошельков отдаёт только число других аккаунтов.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.balance import BalanceHistory
from app.models.referral import ReferralReward
from app.models.secret_promo import PromoFailedAttempt
from app.models.task import Task, TaskSubmission
from app.models.user import User
from app.models.wallet import UserWallet
from app.models.withdraw import OPEN_STATUSES, WithdrawRequest
from app.services.ton_wallet import WalletError, normalize_address

# ── пороги сигналов (фиксированные, без автоблокировок) ──────────────────────
REFERRAL_SHARE_WARN = Decimal("0.50")  # доля рефералов в доходе без пополнений
INVITEE_INACTIVE_MIN_REWARDED = 2  # меньше — сигнал не считаем
INVITEE_INACTIVE_SHARE_WARN = Decimal("0.50")
INVITEE_BURST_COUNT = 5
INVITEE_BURST_HOURS = 24
FAST_EARN_HOURS = 48
FAST_EARN_TON = Decimal("0.20")  # как min_withdraw_ton по умолчанию
WALLET_OVERLAP_MIN = 1
PROMO_FAIL_WARN = 5  # как FAIL_LIMIT секретного промо; старше суток попытки стираются
INTEGRITY_WARN_BELOW = 400  # ниже тира «Нейтрально»
LEDGER_EPS = Decimal("0.00000001")

# Одна таблица: balance_type журнала → группа дохода. Неизвестные типы → other.
INCOME_GROUP_BY_TYPE: dict[str, str] = {
    "tasks": "tasks",
    "partner": "tasks",
    "referral": "referrals",
    "miner": "miner",
    "prize_wheel": "wheel",
    "daily": "daily",
    "promo": "promo",
    "achievement": "achievements",
    "arena_prize": "arena",
    "arena_refund": "refunds",
    "task_refund": "refunds",
    "city_ads_refund": "refunds",
    "withdraw": "refunds",  # возврат отклонённого вывода
    "ton_deposit": "deposits",
    "tower_prize": "tower",
    "admin": "admin",
    "admin_adjust": "admin",
    "manual": "admin",
}

GROUP_LABELS: dict[str, str] = {
    "tasks": "Задания",
    "referrals": "Рефералы",
    "miner": "Майнер",
    "wheel": "Колесо",
    "daily": "Ежедневная отметка",
    "promo": "Промокоды",
    "achievements": "Достижения",
    "arena": "Арена",
    "refunds": "Возвраты",
    "admin": "Админ-корректировки",
    "deposits": "Пополнения",
    "tower": "Башня",
    "other": "Прочее",
}

# Доход для доли рефералов и быстрого заработка: игровые начисления, без пополнений и возвратов.
_EARNED_GROUPS = frozenset(
    {"tasks", "referrals", "miner", "wheel", "daily", "promo", "achievements", "arena", "tower", "admin", "other"}
)


class UserNotFound(Exception):
    pass


def income_group(balance_type: str | None) -> str:
    return INCOME_GROUP_BY_TYPE.get(balance_type or "", "other")


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    aware = _aware(dt)
    return aware.isoformat() if aware else None


def _d(v: Any) -> Decimal:
    if v is None:
        return Decimal("0")
    return Decimal(str(v))


def _ton(v: Any) -> str:
    d = _d(v).quantize(Decimal("0.00000001"))
    return format(d.normalize(), "f")


def _empty_bucket() -> dict[str, Any]:
    return {"amount": Decimal("0"), "count": 0, "first_at": None, "last_at": None}


def _touch(bucket: dict[str, Any], amount: Decimal, count: int, first_at, last_at) -> None:
    bucket["amount"] += amount
    bucket["count"] += int(count or 0)
    fa, la = _aware(first_at), _aware(last_at)
    if fa and (bucket["first_at"] is None or fa < bucket["first_at"]):
        bucket["first_at"] = fa
    if la and (bucket["last_at"] is None or la > bucket["last_at"]):
        bucket["last_at"] = la


def _bucket_out(bucket: dict[str, Any], *, group: str | None = None) -> dict[str, Any]:
    out = {
        "amount": _ton(bucket["amount"]),
        "count": bucket["count"],
        "first_at": _iso(bucket["first_at"]),
        "last_at": _iso(bucket["last_at"]),
    }
    if group is not None:
        out["group"] = group
        out["label"] = GROUP_LABELS[group]
    return out


def _signal(code: str, severity: str, text: str, numbers: dict[str, Any]) -> dict[str, Any]:
    return {"code": code, "severity": severity, "text": text, "numbers": numbers}


async def _ledger_groups(session: AsyncSession, user_id: int) -> list[Any]:
    return (
        await session.execute(
            select(
                BalanceHistory.balance_type,
                BalanceHistory.operation_type,
                func.coalesce(func.sum(BalanceHistory.amount), 0),
                func.count(BalanceHistory.id),
                func.min(BalanceHistory.created_at),
                func.max(BalanceHistory.created_at),
            )
            .where(BalanceHistory.user_id == user_id)
            .group_by(BalanceHistory.balance_type, BalanceHistory.operation_type)
        )
    ).all()


async def _open_withdraw(session: AsyncSession, user_id: int) -> bool:
    n = await session.scalar(
        select(func.count(WithdrawRequest.id)).where(
            WithdrawRequest.user_id == user_id,
            WithdrawRequest.status.in_(OPEN_STATUSES),
        )
    )
    return int(n or 0) > 0


async def _invitee_created_ats(session: AsyncSession, user_id: int) -> list[datetime]:
    rows = (
        await session.scalars(select(User.created_at).where(User.referred_by_id == user_id))
    ).all()
    return [_aware(t) for t in rows if t is not None]


def _burst_max(times: list[datetime], window: timedelta) -> int:
    if not times:
        return 0
    ordered = sorted(times)
    best = 1
    j = 0
    for i, t in enumerate(ordered):
        while ordered[j] + window < t:
            j += 1
        best = max(best, i - j + 1)
    return best


async def _inactive_invitees(session: AsyncSession, user_id: int) -> tuple[int, int]:
    """Сколько приглашённых с наградой и сколько из них заходили после awarded_at.

    Активность — users.last_seen_at позже awarded_at. Отдельного журнала действий нет.
    """
    rewarded = int(
        (
            await session.execute(
                select(func.count(ReferralReward.id)).where(ReferralReward.inviter_id == user_id)
            )
        ).scalar_one()
        or 0
    )
    if rewarded == 0:
        return 0, 0
    active = int(
        (
            await session.execute(
                select(func.count(ReferralReward.id))
                .select_from(ReferralReward)
                .join(User, User.id == ReferralReward.invitee_id)
                .where(
                    ReferralReward.inviter_id == user_id,
                    User.last_seen_at.is_not(None),
                    User.last_seen_at > ReferralReward.awarded_at,
                )
            )
        ).scalar_one()
        or 0
    )
    return rewarded, active


async def _self_review_counts(session: AsyncSession, user_id: int) -> tuple[int, int]:
    """Автор одобряет своих приглашённых; приглашённый одобряет пригласившего (и наоборот)."""
    author_of_invitees = int(
        (
            await session.execute(
                select(func.count(TaskSubmission.id))
                .select_from(TaskSubmission)
                .join(Task, Task.id == TaskSubmission.task_id)
                .join(User, User.id == TaskSubmission.user_id)
                .where(
                    Task.creator_id == user_id,
                    TaskSubmission.reviewed_by_id == user_id,
                    TaskSubmission.status == "approved",
                    User.referred_by_id == user_id,
                )
            )
        ).scalar_one()
        or 0
    )
    invitee_of_inviter = int(
        (
            await session.execute(
                select(func.count(TaskSubmission.id))
                .select_from(TaskSubmission)
                .join(Task, Task.id == TaskSubmission.task_id)
                .join(User, User.id == TaskSubmission.reviewed_by_id)
                .where(
                    TaskSubmission.reviewed_by_id == user_id,
                    TaskSubmission.status == "approved",
                    User.referred_by_id == Task.creator_id,
                    Task.creator_id != user_id,
                )
            )
        ).scalar_one()
        or 0
    )
    invitees_reviewed_author = int(
        (
            await session.execute(
                select(func.count(TaskSubmission.id))
                .select_from(TaskSubmission)
                .join(Task, Task.id == TaskSubmission.task_id)
                .join(User, User.id == TaskSubmission.reviewed_by_id)
                .where(
                    Task.creator_id == user_id,
                    TaskSubmission.status == "approved",
                    TaskSubmission.reviewed_by_id != user_id,
                    User.referred_by_id == user_id,
                )
            )
        ).scalar_one()
        or 0
    )
    return author_of_invitees, invitee_of_inviter + invitees_reviewed_author


def _try_raw(value: str) -> str | None:
    try:
        raw, _friendly = normalize_address(value)
        return raw
    except (WalletError, Exception):
        return None


async def _wallet_overlap_count(session: AsyncSession, user_id: int) -> int | None:
    """Число других аккаунтов с тем же кошельком. Адреса наружу не отдаём.

    None — у игрока нет ни привязки, ни заявки на вывод: сигнала нет.
    """
    wallet_rows = (
        await session.execute(
            select(UserWallet.address_raw, UserWallet.address).where(UserWallet.user_id == user_id)
        )
    ).all()
    withdraw_addrs = (
        await session.scalars(select(WithdrawRequest.wallet_address).where(WithdrawRequest.user_id == user_id))
    ).all()
    raws: set[str] = set()
    friendly: set[str] = set()
    for raw, addr in wallet_rows:
        if raw:
            raws.add(raw)
        if addr:
            friendly.add(addr)
            n = _try_raw(addr)
            if n:
                raws.add(n)
    for addr in withdraw_addrs:
        if not addr:
            continue
        friendly.add(addr)
        n = _try_raw(addr)
        if n:
            raws.add(n)
            try:
                _r, fr = normalize_address(addr)
                friendly.add(fr)
            except (WalletError, Exception):
                pass
    if not raws and not friendly:
        return None

    other_ids: set[int] = set()
    if raws:
        rows = (
            await session.scalars(
                select(UserWallet.user_id).where(
                    UserWallet.address_raw.in_(raws),
                    UserWallet.user_id != user_id,
                )
            )
        ).all()
        other_ids.update(int(x) for x in rows)
    if friendly:
        rows = (
            await session.scalars(
                select(WithdrawRequest.user_id).where(
                    WithdrawRequest.wallet_address.in_(friendly),
                    WithdrawRequest.user_id != user_id,
                )
            )
        ).all()
        other_ids.update(int(x) for x in rows)
        rows = (
            await session.scalars(
                select(UserWallet.user_id).where(
                    UserWallet.address.in_(friendly),
                    UserWallet.user_id != user_id,
                )
            )
        ).all()
        other_ids.update(int(x) for x in rows)
    return len(other_ids)


async def build_summary(session: AsyncSession, user_id: int, *, now: datetime | None = None) -> dict[str, Any]:
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFound(f"user {user_id}")

    now = _aware(now) or datetime.now(timezone.utc)
    inviter = None
    if user.referred_by_id:
        inv = await session.get(User, int(user.referred_by_id))
        inviter = {
            "id": int(user.referred_by_id),
            "username": inv.username if inv else None,
            "first_name": inv.first_name if inv else None,
        }

    current = _d(user.balance)
    ledger_rows = await _ledger_groups(session, user_id)

    credits = Decimal("0")
    debits = Decimal("0")
    by_type: dict[str, dict[str, Any]] = {}
    income_buckets = {key: _empty_bucket() for key in GROUP_LABELS}
    expenses = _empty_bucket()
    withdrawals = _empty_bucket()

    for balance_type, op, amount, count, first_at, last_at in ledger_rows:
        amt = _d(amount)
        bt = str(balance_type or "")
        slot = by_type.setdefault(bt, {"credits": Decimal("0"), "debits": Decimal("0"), "count": 0})
        slot["count"] += int(count or 0)
        if op == "credit":
            credits += amt
            slot["credits"] += amt
            if amt > 0:
                group = income_group(bt)
                _touch(income_buckets[group], amt, count, first_at, last_at)
        else:
            debits += amt
            slot["debits"] += amt
            if bt == "withdraw":
                _touch(withdrawals, amt, count, first_at, last_at)
            else:
                _touch(expenses, amt, count, first_at, last_at)

    ledger_sum = credits - debits
    difference = current - ledger_sum
    mismatch = abs(difference) > LEDGER_EPS

    earned = sum((income_buckets[g]["amount"] for g in _EARNED_GROUPS), Decimal("0"))
    referral_income = income_buckets["referrals"]["amount"]

    groups_out = [
        _bucket_out(income_buckets[key], group=key)
        for key in GROUP_LABELS
        if income_buckets[key]["count"] > 0
    ]

    by_type_out = [
        {
            "balance_type": bt,
            "credits": _ton(vals["credits"]),
            "debits": _ton(vals["debits"]),
            "net": _ton(vals["credits"] - vals["debits"]),
            "count": vals["count"],
        }
        for bt, vals in sorted(by_type.items())
    ]

    signals: list[dict[str, Any]] = []

    if earned > 0:
        share = referral_income / earned
        if share >= REFERRAL_SHARE_WARN:
            pct = int((share * 100).quantize(Decimal("1")))
            signals.append(
                _signal(
                    "referral_share",
                    "warn",
                    f"Рефералы дают {pct}% дохода без пополнений (порог {int(REFERRAL_SHARE_WARN * 100)}%).",
                    {
                        "referral_ton": _ton(referral_income),
                        "earned_ton": _ton(earned),
                        "share": _ton(share),
                        "threshold": _ton(REFERRAL_SHARE_WARN),
                    },
                )
            )

    rewarded, active_after = await _inactive_invitees(session, user_id)
    if rewarded >= INVITEE_INACTIVE_MIN_REWARDED:
        inactive = rewarded - active_after
        share_inact = Decimal(inactive) / Decimal(rewarded)
        if share_inact >= INVITEE_INACTIVE_SHARE_WARN:
            signals.append(
                _signal(
                    "invitees_inactive",
                    "warn",
                    f"После реферальной награды заходили {active_after} из {rewarded} приглашённых "
                    f"(по last_seen_at; отдельного журнала действий нет).",
                    {
                        "rewarded": rewarded,
                        "active_after": active_after,
                        "inactive": inactive,
                        "threshold_share": _ton(INVITEE_INACTIVE_SHARE_WARN),
                    },
                )
            )

    invitee_times = await _invitee_created_ats(session, user_id)
    burst = _burst_max(invitee_times, timedelta(hours=INVITEE_BURST_HOURS))
    if burst >= INVITEE_BURST_COUNT:
        signals.append(
            _signal(
                "invitee_burst",
                "warn",
                f"За {INVITEE_BURST_HOURS} ч зарегистрировались {burst} приглашённых "
                f"(порог {INVITEE_BURST_COUNT}).",
                {
                    "burst": burst,
                    "window_hours": INVITEE_BURST_HOURS,
                    "threshold": INVITEE_BURST_COUNT,
                    "invitees": len(invitee_times),
                },
            )
        )

    author_n, invitee_n = await _self_review_counts(session, user_id)
    if author_n or invitee_n:
        parts = []
        if author_n:
            parts.append(f"одобрил выполнения своих приглашённых: {author_n}")
        if invitee_n:
            parts.append(f"одобрил задания пригласившего: {invitee_n}")
        signals.append(
            _signal(
                "referral_self_review",
                "warn",
                "Связка приглашений и проверки заданий: " + "; ".join(parts) + ".",
                {"author_approved_invitees": author_n, "invitee_approved_inviter": invitee_n},
            )
        )

    created = _aware(user.created_at) or now
    age = now - created
    age_hours = max(age.total_seconds() / 3600, 0)
    if age <= timedelta(hours=FAST_EARN_HOURS) and earned >= FAST_EARN_TON:
        signals.append(
            _signal(
                "fast_earn",
                "warn",
                f"За {int(age_hours)} ч с регистрации доход без пополнений {_ton(earned)} TON "
                f"(порог {_ton(FAST_EARN_TON)} TON за {FAST_EARN_HOURS} ч).",
                {
                    "earned_ton": _ton(earned),
                    "age_hours": int(age_hours),
                    "threshold_ton": _ton(FAST_EARN_TON),
                    "threshold_hours": FAST_EARN_HOURS,
                },
            )
        )

    overlap = await _wallet_overlap_count(session, user_id)
    if overlap is not None and overlap >= WALLET_OVERLAP_MIN:
        signals.append(
            _signal(
                "wallet_overlap",
                "warn",
                f"Кошелёк совпадает ещё с {overlap} аккаунт(ами).",
                {"other_accounts": overlap, "threshold": WALLET_OVERLAP_MIN},
            )
        )

    if mismatch:
        signals.append(
            _signal(
                "ledger_mismatch",
                "warn",
                f"Журнал и баланс расходятся на {_ton(difference)} TON.",
                {
                    "current": _ton(current),
                    "ledger_sum": _ton(ledger_sum),
                    "difference": _ton(difference),
                },
            )
        )

    fail_n = int(
        (
            await session.execute(
                select(func.count(PromoFailedAttempt.id)).where(PromoFailedAttempt.user_id == user_id)
            )
        ).scalar_one()
        or 0
    )
    if fail_n >= PROMO_FAIL_WARN:
        signals.append(
            _signal(
                "promo_failures",
                "warn",
                f"Неудачных попыток промокода: {fail_n} (порог {PROMO_FAIL_WARN}; хранятся около суток).",
                {"failures": fail_n, "threshold": PROMO_FAIL_WARN},
            )
        )

    score = int(user.integrity if user.integrity is not None else 500)
    tier = user.integrity_tier or "neutral"
    integ_sev = "warn" if score < INTEGRITY_WARN_BELOW else "info"
    signals.append(
        _signal(
            "integrity",
            integ_sev,
            f"Счёт Честности: {score} ({tier}), теневой режим.",
            {"score": score, "tier": tier, "warn_below": INTEGRITY_WARN_BELOW},
        )
    )

    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "created_at": _iso(user.created_at),
            "referred_by": inviter,
            "balances": [{"balance_type": "ton", "amount": _ton(current)}],
            "has_open_withdraw": await _open_withdraw(session, user_id),
        },
        "reconciliation": {
            "balance_type": "ton",
            "current": _ton(current),
            "ledger_sum": _ton(ledger_sum),
            "difference": _ton(difference),
            "mismatch": mismatch,
            "by_type": by_type_out,
        },
        "income": {
            "groups": groups_out,
            "expenses": _bucket_out(expenses),
            "withdrawals": _bucket_out(withdrawals),
        },
        "signals": signals,
        "integrity": {"score": score, "tier": tier, "shadow_mode": True},
    }


async def warn_counts_for_users(
    session: AsyncSession, user_ids: list[int], *, now: datetime | None = None
) -> dict[int, int]:
    """Число warn-сигналов сводки для каждого id. Те же правила, что у build_summary."""
    out: dict[int, int] = {}
    for uid in user_ids:
        try:
            summary = await build_summary(session, uid, now=now)
        except UserNotFound:
            continue
        out[uid] = sum(1 for s in summary["signals"] if s.get("severity") == "warn")
    return out
