"""Список игроков для владельца: поиск, сортировки, фильтры. Только чтение."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.balance import BalanceHistory
from app.models.secret_promo import PromoFailedAttempt
from app.models.user import User
from app.models.wallet import UserWallet
from app.models.withdraw import OPEN_STATUSES, WithdrawRequest
from app.services.owner_user_summary import (
    FAST_EARN_HOURS,
    INTEGRITY_WARN_BELOW,
    LEDGER_EPS,
    PROMO_FAIL_WARN,
    _EARNED_GROUPS,
    _d,
    _iso,
    _ton,
    income_group,
    warn_counts_for_users,
)
from app.services.role_admin import _escape_like

PAGE_SIZE = 30
MAX_PAGE_SIZE = 100
SORTS = ("default", "balance", "created_at", "income", "withdrawn")


def _search_clause(q: str):
    text = q.strip().lstrip("@").strip()
    if not text:
        return None
    like_prefix = _escape_like(text) + "%"
    like_any = "%" + _escape_like(text) + "%"
    cond = or_(
        User.username.ilike(like_prefix, escape="\\"),
        User.first_name.ilike(like_any, escape="\\"),
        User.last_name.ilike(like_any, escape="\\"),
    )
    if text.isdigit():
        cond = or_(cond, User.id == int(text))
    return cond


async def _income_map(session: AsyncSession, user_ids: list[int]) -> dict[int, Decimal]:
    if not user_ids:
        return {}
    extra = (
        await session.execute(
            select(BalanceHistory.user_id, BalanceHistory.balance_type, func.coalesce(func.sum(BalanceHistory.amount), 0))
            .where(
                BalanceHistory.user_id.in_(user_ids),
                BalanceHistory.operation_type == "credit",
            )
            .group_by(BalanceHistory.user_id, BalanceHistory.balance_type)
        )
    ).all()
    out = {uid: Decimal("0") for uid in user_ids}
    for uid, bt, amt in extra:
        if income_group(bt) in _EARNED_GROUPS:
            out[int(uid)] = out.get(int(uid), Decimal("0")) + _d(amt)
    return out


async def _withdrawn_map(session: AsyncSession, user_ids: list[int]) -> dict[int, Decimal]:
    if not user_ids:
        return {}
    rows = (
        await session.execute(
            select(WithdrawRequest.user_id, func.coalesce(func.sum(WithdrawRequest.amount), 0))
            .where(WithdrawRequest.user_id.in_(user_ids), WithdrawRequest.status == "paid")
            .group_by(WithdrawRequest.user_id)
        )
    ).all()
    return {int(uid): _d(amt) for uid, amt in rows}


async def _open_map(session: AsyncSession, user_ids: list[int]) -> dict[int, Decimal]:
    if not user_ids:
        return {}
    rows = (
        await session.execute(
            select(WithdrawRequest.user_id, func.coalesce(func.sum(WithdrawRequest.amount), 0))
            .where(WithdrawRequest.user_id.in_(user_ids), WithdrawRequest.status.in_(OPEN_STATUSES))
            .group_by(WithdrawRequest.user_id)
        )
    ).all()
    return {int(uid): _d(amt) for uid, amt in rows}


async def _invitee_map(session: AsyncSession, user_ids: list[int]) -> dict[int, int]:
    if not user_ids:
        return {}
    rows = (
        await session.execute(
            select(User.referred_by_id, func.count(User.id))
            .where(User.referred_by_id.in_(user_ids))
            .group_by(User.referred_by_id)
        )
    ).all()
    return {int(uid): int(n) for uid, n in rows if uid is not None}


async def _signal_candidate_ids(session: AsyncSession, pool: list[int], *, now: datetime) -> list[int]:
    """Сузить пул до тех, у кого warn-сигнал вообще возможен. Дальше точный досчёт сводкой."""
    if not pool:
        return []
    cand: set[int] = set()
    rows = (
        await session.scalars(select(User.id).where(User.id.in_(pool), User.integrity < INTEGRITY_WARN_BELOW))
    ).all()
    cand.update(int(x) for x in rows)

    fail_rows = (
        await session.execute(
            select(PromoFailedAttempt.user_id, func.count(PromoFailedAttempt.id))
            .where(PromoFailedAttempt.user_id.in_(pool))
            .group_by(PromoFailedAttempt.user_id)
            .having(func.count(PromoFailedAttempt.id) >= PROMO_FAIL_WARN)
        )
    ).all()
    cand.update(int(uid) for uid, _n in fail_rows)

    young = (
        await session.scalars(
            select(User.id).where(User.id.in_(pool), User.created_at >= now - timedelta(hours=FAST_EARN_HOURS))
        )
    ).all()
    cand.update(int(x) for x in young)

    inviters = (
        await session.scalars(select(User.referred_by_id).where(User.referred_by_id.in_(pool)).distinct())
    ).all()
    cand.update(int(x) for x in inviters if x is not None)

    ledger = (
        await session.execute(
            select(
                BalanceHistory.user_id,
                func.coalesce(
                    func.sum(
                        case(
                            (BalanceHistory.operation_type == "credit", BalanceHistory.amount),
                            else_=-BalanceHistory.amount,
                        )
                    ),
                    0,
                ),
            )
            .where(BalanceHistory.user_id.in_(pool))
            .group_by(BalanceHistory.user_id)
        )
    ).all()
    ledger_map = {int(uid): _d(net) for uid, net in ledger}
    users = (await session.scalars(select(User).where(User.id.in_(pool)))).all()
    for u in users:
        if abs(_d(u.balance) - ledger_map.get(u.id, Decimal("0"))) > LEDGER_EPS:
            cand.add(u.id)

    ref_rows = (
        await session.scalars(
            select(BalanceHistory.user_id)
            .where(
                BalanceHistory.user_id.in_(pool),
                BalanceHistory.operation_type == "credit",
                BalanceHistory.balance_type == "referral",
            )
            .distinct()
        )
    ).all()
    cand.update(int(x) for x in ref_rows)

    shared_raw = (
        await session.scalars(
            select(UserWallet.address_raw)
            .group_by(UserWallet.address_raw)
            .having(func.count(func.distinct(UserWallet.user_id)) > 1)
        )
    ).all()
    if shared_raw:
        owners = (
            await session.scalars(
                select(UserWallet.user_id).where(
                    UserWallet.user_id.in_(pool),
                    UserWallet.address_raw.in_(list(shared_raw)),
                )
            )
        ).all()
        cand.update(int(x) for x in owners)

    reviewers = (
        await session.scalars(
            select(User.id).where(User.id.in_(pool), User.referred_by_id.is_not(None))
        )
    ).all()
    cand.update(int(x) for x in reviewers)

    return [uid for uid in pool if uid in cand]


async def list_users(
    session: AsyncSession,
    *,
    q: str | None = None,
    sort: str = "default",
    order: str = "desc",
    has_open_withdraw: bool | None = None,
    has_signals: bool | None = None,
    offset: int = 0,
    limit: int = PAGE_SIZE,
    now: datetime | None = None,
) -> dict[str, Any]:
    if sort not in SORTS:
        raise ValueError("unknown sort")
    if order not in ("asc", "desc"):
        raise ValueError("unknown order")
    limit = max(1, min(int(limit), MAX_PAGE_SIZE))
    offset = max(0, int(offset))
    now = now or datetime.now(timezone.utc)

    base = select(User.id)
    clause = _search_clause(q or "")
    if clause is not None:
        base = base.where(clause)
    if has_open_withdraw is True:
        open_ids = select(WithdrawRequest.user_id).where(WithdrawRequest.status.in_(OPEN_STATUSES))
        base = base.where(User.id.in_(open_ids))
    elif has_open_withdraw is False:
        open_ids = select(WithdrawRequest.user_id).where(WithdrawRequest.status.in_(OPEN_STATUSES))
        base = base.where(User.id.notin_(open_ids))

    pool = [int(x) for x in (await session.scalars(base)).all()]

    if has_signals is not None:
        candidates = await _signal_candidate_ids(session, pool, now=now)
        counts = await warn_counts_for_users(session, candidates, now=now)
        signaled = {uid for uid, n in counts.items() if n > 0}
        if has_signals:
            pool = [uid for uid in pool if uid in signaled]
        else:
            pool = [uid for uid in pool if uid not in signaled]

    income = await _income_map(session, pool) if sort == "income" else {}
    withdrawn = await _withdrawn_map(session, pool) if sort == "withdrawn" else {}
    open_amt = await _open_map(session, pool)
    users = {u.id: u for u in (await session.scalars(select(User).where(User.id.in_(pool or [-1])))).all()}

    def sort_key(uid: int):
        u = users[uid]
        if sort == "default":
            return (1 if uid in open_amt else 0, _d(u.balance), uid)
        if sort == "balance":
            return (_d(u.balance), uid)
        if sort == "created_at":
            ts = u.created_at.timestamp() if u.created_at else 0
            return (ts, uid)
        if sort == "income":
            return (income.get(uid, Decimal("0")), uid)
        return (withdrawn.get(uid, Decimal("0")), uid)

    reverse = True if sort == "default" else order == "desc"
    ordered = sorted(pool, key=sort_key, reverse=reverse)
    total = len(ordered)
    page_ids = ordered[offset : offset + limit]

    if sort != "income":
        income = await _income_map(session, page_ids)
    if sort != "withdrawn":
        withdrawn = await _withdrawn_map(session, page_ids)
    invitees = await _invitee_map(session, page_ids)
    warns = await warn_counts_for_users(session, page_ids, now=now)

    items = []
    for uid in page_ids:
        u = users[uid]
        items.append(
            {
                "id": u.id,
                "username": u.username,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "created_at": _iso(u.created_at),
                "balance": _ton(u.balance),
                "income_total": _ton(income.get(uid, Decimal("0"))),
                "withdrawn_total": _ton(withdrawn.get(uid, Decimal("0"))),
                "open_withdraw_amount": _ton(open_amt[uid]) if uid in open_amt else None,
                "invitee_count": invitees.get(uid, 0),
                "warn_signal_count": warns.get(uid, 0),
            }
        )
    return {"items": items, "total": total, "offset": offset, "limit": limit}
