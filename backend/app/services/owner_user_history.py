"""История журнала игрока для владельца. Только чтение, без telegram_id и адресов кошельков."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.achievement import AchievementAward
from app.models.arena import ArenaEntry
from app.models.balance import BalanceHistory
from app.models.city_ad import CityAd
from app.models.promo import PromoCode
from app.models.referral import ReferralReward
from app.models.task import Task, TaskPurchase, TaskSubmission
from app.models.tower import TowerMonth, TowerMonthResult
from app.models.user import User
from app.models.withdraw import WithdrawRequest
from app.services.achievement_rules import BRANCH_NAMES
from app.services.balance_history import LABELS, WITHDRAW_STATUS_RU, kind_of
from app.services.owner_user_summary import (
    GROUP_LABELS,
    INCOME_GROUP_BY_TYPE,
    UserNotFound,
    _aware,
    _iso,
    _ton,
    income_group,
)

PAGE_SIZE = 30
MAX_PAGE_SIZE = 100
DIRECTIONS = ("credit", "debit")

# Подпись по типу, если ссылки на источник нет (колесо, ежедневка, майнер).
_TYPE_LABELS: dict[str, str] = {
    "prize_wheel": "Колесо",
    "daily": "Ежедневная отметка",
    "miner": "Майнер",
    "upgrade_burn": "Усиление майнера",
    "ton_deposit": "Пополнение TON",
    "withdraw": "Вывод TON",
}


HISTORY_GROUP_LABELS: dict[str, str] = {**GROUP_LABELS, "withdrawals": "Вывод"}


def history_group(balance_type: str | None, operation_type: str | None) -> str:
    """Группа строки истории. Списание withdraw — «Вывод», приход withdraw — «Возвраты»."""
    if (balance_type or "") == "withdraw" and operation_type == "debit":
        return "withdrawals"
    return income_group(balance_type)


def types_for_group(group: str) -> tuple[str, ...] | None:
    """Типы журнала группы. None — неизвестная группа. Для other — пустой кортеж (особый фильтр)."""
    if group == "other":
        return ()
    if group == "withdrawals":
        return ("withdraw",)
    if group not in GROUP_LABELS:
        return None
    return tuple(bt for bt, g in INCOME_GROUP_BY_TYPE.items() if g == group)


def _parse_bound(raw: str | None, *, end: bool) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        day = datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        return day + timedelta(days=1) if end else day
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return _aware(dt)


def _display_name(u: User | None) -> str:
    if u is None:
        return "игрок удалён"
    if u.username:
        return f"@{u.username}"
    name = " ".join(x for x in (u.first_name, u.last_name) if x)
    return name or f"#{u.id}"


async def _load_map(session: AsyncSession, model, ids: set[int]) -> dict[int, Any]:
    if not ids:
        return {}
    rows = (await session.scalars(select(model).where(model.id.in_(ids)))).all()
    return {int(r.id): r for r in rows}


async def _sources(session: AsyncSession, rows: list[BalanceHistory]) -> dict[int, dict[str, Any]]:
    """history.id → source. Подписи грузим пачкой по типу ссылки."""
    by_ref: dict[str, set[int]] = {}
    for r in rows:
        if r.reference_type and r.reference_id:
            by_ref.setdefault(r.reference_type, set()).add(int(r.reference_id))

    tasks = await _load_map(session, Task, by_ref.get("task", set()))
    subs = await _load_map(session, TaskSubmission, by_ref.get("task_submission", set()))
    purchases = await _load_map(session, TaskPurchase, by_ref.get("task_purchase", set()))
    extra_task_ids = {int(s.task_id) for s in subs.values()} | {int(p.task_id) for p in purchases.values()}
    extra_task_ids -= set(tasks)
    if extra_task_ids:
        tasks.update(await _load_map(session, Task, extra_task_ids))

    rewards = await _load_map(session, ReferralReward, by_ref.get("referral_reward", set()))
    invitee_ids = {int(rw.invitee_id) for rw in rewards.values()}
    invitees = await _load_map(session, User, invitee_ids)

    promos = await _load_map(session, PromoCode, by_ref.get("promo", set()))
    awards = await _load_map(session, AchievementAward, by_ref.get("achievement", set()))
    withdraws = await _load_map(session, WithdrawRequest, by_ref.get("withdraw", set()))
    entries = await _load_map(session, ArenaEntry, by_ref.get("arena_entry", set()))
    ads = await _load_map(session, CityAd, by_ref.get("city_ad", set()))
    tower_results = await _load_map(session, TowerMonthResult, by_ref.get("tower_month_result", set()))
    month_ids = {int(tr.tower_month_id) for tr in tower_results.values()}
    months = await _load_map(session, TowerMonth, month_ids)

    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        group = income_group(r.balance_type)
        kind = kind_of(r.operation_type, r.balance_type)
        fallback = _TYPE_LABELS.get(r.balance_type or "") or LABELS.get(kind) or GROUP_LABELS.get(group, "Прочее")
        src: dict[str, Any] = {
            "reference_type": r.reference_type,
            "reference_id": r.reference_id,
            "label": fallback,
            "path": None,
        }
        rt, rid = r.reference_type, r.reference_id
        if not rt or not rid:
            src["path"] = None
            out[r.id] = src
            continue

        if rt == "task":
            task = tasks.get(int(rid))
            src["label"] = f"Задание «{task.title}»" if task else f"Задание #{rid} удалено"
            src["path"] = f"/tasks/{rid}" if task else None
        elif rt == "task_submission":
            sub = subs.get(int(rid))
            task = tasks.get(int(sub.task_id)) if sub else None
            if task:
                src["label"] = f"Задание «{task.title}»"
                src["path"] = f"/tasks/{task.id}"
            else:
                src["label"] = f"Выполнение #{rid} удалено"
        elif rt == "task_purchase":
            buy = purchases.get(int(rid))
            task = tasks.get(int(buy.task_id)) if buy else None
            if task:
                src["label"] = f"Услуга «{task.title}»"
                src["path"] = f"/tasks/{task.id}"
            else:
                src["label"] = f"Покупка #{rid} удалена"
        elif rt == "referral_reward":
            rw = rewards.get(int(rid))
            invitee = invitees.get(int(rw.invitee_id)) if rw else None
            if rw:
                src["label"] = f"Приглашённый {_display_name(invitee)}"
                src["path"] = f"/owner/users/{rw.invitee_id}" if invitee else None
            else:
                src["label"] = f"Реферальная награда #{rid} удалена"
        elif rt == "promo":
            promo = promos.get(int(rid))
            src["label"] = f"Промокод {promo.code}" if promo else f"Промокод #{rid} удалён"
        elif rt == "achievement":
            award = awards.get(int(rid))
            if award:
                branch = BRANCH_NAMES.get(award.branch, (award.branch, award.branch))[0]
                src["label"] = f"Достижение: {branch} · {award.tier}"
                src["path"] = "/achievements"
            else:
                src["label"] = f"Достижение #{rid} удалено"
        elif rt == "withdraw":
            req = withdraws.get(int(rid))
            if req:
                st = WITHDRAW_STATUS_RU.get(req.status, req.status)
                src["label"] = f"Заявка на вывод #{req.id} · {st}"
                src["path"] = "/withdraws"
                src["withdraw_id"] = req.id
                src["withdraw_status"] = req.status
            else:
                src["label"] = f"Заявка на вывод #{rid} удалена"
        elif rt == "arena_entry":
            entry = entries.get(int(rid))
            if entry:
                src["label"] = f"Арена · комната #{entry.room_id}"
                src["path"] = f"/arena/{entry.room_id}"
            else:
                src["label"] = f"Место Арены #{rid} удалено"
        elif rt == "city_ad":
            ad = ads.get(int(rid))
            if ad:
                src["label"] = f"Реклама «{ad.title}»"
                src["path"] = "/ads"
            else:
                src["label"] = f"Объявление #{rid} удалено"
        elif rt == "tower_month_result":
            tr = tower_results.get(int(rid))
            month = months.get(int(tr.tower_month_id)) if tr else None
            if tr and month:
                key = month.month.isoformat()[:7] if hasattr(month.month, "isoformat") else str(month.month)
                src["label"] = f"Башня · {key} · {tr.place} место"
                src["path"] = "/tower/top"
            else:
                src["label"] = f"Приз Башни #{rid} удалён"
        elif rt == "ton_deposit":
            src["label"] = "Пополнение TON"
            src["path"] = "/wallet"
        elif rt in ("miner", "daily", "prize_wheel"):
            src["label"] = fallback
            if rt == "miner":
                src["path"] = "/miner"
            elif rt == "prize_wheel":
                src["path"] = "/wheel"
        else:
            src["label"] = f"{fallback} · {rt} #{rid}"
        out[r.id] = src
    return out


async def list_history(
    session: AsyncSession,
    user_id: int,
    *,
    group: str | None = None,
    balance_type: str | None = None,
    direction: str | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: int | None = None,
    limit: int = PAGE_SIZE,
) -> dict[str, Any]:
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFound(f"user {user_id}")
    if direction and direction not in DIRECTIONS:
        raise ValueError("unknown direction")
    if group:
        mapped = types_for_group(group)
        if mapped is None:
            raise ValueError("unknown group")

    limit = max(1, min(int(limit), MAX_PAGE_SIZE))
    q = select(BalanceHistory).where(BalanceHistory.user_id == user_id)
    if group:
        mapped = types_for_group(group)
        if group == "other":
            known = tuple(INCOME_GROUP_BY_TYPE)
            q = q.where(BalanceHistory.balance_type.notin_(known))
        elif group == "refunds":
            q = q.where(BalanceHistory.balance_type.in_(mapped or ("__none__",)))
            q = q.where(
                ~(
                    (BalanceHistory.balance_type == "withdraw")
                    & (BalanceHistory.operation_type == "debit")
                )
            )
        elif group == "withdrawals":
            q = q.where(
                BalanceHistory.balance_type == "withdraw",
                BalanceHistory.operation_type == "debit",
            )
        else:
            q = q.where(BalanceHistory.balance_type.in_(mapped or ("__none__",)))
    if balance_type:
        q = q.where(BalanceHistory.balance_type == balance_type)
    if direction:
        q = q.where(BalanceHistory.operation_type == direction)
    start = _parse_bound(since, end=False)
    stop = _parse_bound(until, end=True)
    if start is not None:
        q = q.where(BalanceHistory.created_at >= start)
    if stop is not None:
        # дата YYYY-MM-DD уже сдвинута на следующие сутки; ISO-время — включительно через < stop+eps не нужно
        if until and len(until.strip()) == 10:
            q = q.where(BalanceHistory.created_at < stop)
        else:
            q = q.where(BalanceHistory.created_at <= stop)
    if cursor is not None:
        q = q.where(BalanceHistory.id < int(cursor))

    rows = list((await session.scalars(q.order_by(BalanceHistory.id.desc()).limit(limit + 1))).all())
    more = len(rows) > limit
    rows = rows[:limit]
    sources = await _sources(session, rows)
    items = []
    for r in rows:
        group_key = history_group(r.balance_type, r.operation_type)
        items.append(
            {
                "id": r.id,
                "created_at": _iso(r.created_at),
                "operation_type": r.operation_type,
                "direction": r.operation_type,
                "balance_type": r.balance_type,
                "group": group_key,
                "group_label": HISTORY_GROUP_LABELS[group_key],
                "amount": _ton(r.amount),
                "balance_after": _ton(r.balance_after),
                "description": r.description,
                "source": sources[r.id],
            }
        )
    return {
        "user_id": user_id,
        "items": items,
        "next_cursor": rows[-1].id if more and rows else None,
    }
