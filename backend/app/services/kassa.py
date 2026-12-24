"""Дашборд «Касса»: финансовая сводка для владельца (вкладка «Сводка» в кабинете).

Собирает пять блоков из БД и (по возможности) реальные балансы кошельков проекта из toncenter:
- Деньги: пополнения, выплаченные выводы, чистый поток, расчётный остаток по БД, реальные балансы
  в блокчейне и сверка (блокчейн минус БД).
- Доход проекта и выплаты игрокам за выбранный период (по московским суткам с 00:00 МСК) + нетто.
- Обязательства перед игроками (текущий снимок).
- Очереди в Кассе (открытые выводы, крупные заявки, незачисленные пополнения).
- Резерв к ориентиру 110% (только отображение, ничего не блокирует).

Адреса кошельков наружу не отдаются: только русские подписи («Кошелёк пополнений», «Кошелёк выплат»
или «Кошелёк проекта») и суммы. Ошибка или таймаут toncenter никогда не валят эндпоинт.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

import httpx
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings as app_settings
from app.models.achievement import AchievementAward
from app.models.arena import ArenaEntry, ArenaRoom
from app.models.balance import BalanceHistory
from app.models.city_ad import CityAd
from app.models.deposit import TonDeposit
from app.models.miner import Miner
from app.models.task import Task, TaskPurchase
from app.models.tower import TowerMonthResult
from app.models.user import User
from app.models.withdraw import OPEN_STATUSES, WithdrawRequest
from app.services import gameday
from app.services import ton_deposits as td
from app.services import withdraw_limits as wlimits
from app.services.economy import get_setting
from app.services.ton_wallet import WalletError, normalize_address

logger = logging.getLogger(__name__)

Period = Literal["today", "7d", "30d", "all"]
VALID_PERIODS: tuple[Period, ...] = ("today", "7d", "30d", "all")

NANO = Decimal("1000000000")
ZERO = Decimal("0")
RESERVE_TARGET_PCT = Decimal("110")
ONCHAIN_CACHE_TTL_SEC = 60.0
ONCHAIN_TIMEOUT_SEC = 5.0

# Кэш балансов toncenter в памяти процесса: ключ = (network, ((key, raw_addr), ...))
_onchain_cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, dict[str, Any]]] = {}


def reset_cache() -> None:
    """Сброс кэша балансов toncenter (для тестов)."""
    _onchain_cache.clear()


def _d(val: Any) -> Decimal:
    if val is None:
        return ZERO
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _nano_to_ton(nano: Any) -> Decimal:
    if nano is None:
        return ZERO
    return Decimal(int(nano)) / NANO


def _fmt_ton(val: Decimal | None) -> str | None:
    if val is None:
        return None
    q = val.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    s = format(q, "f").rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def period_start_utc(period: Period, now: datetime | None = None) -> datetime | None:
    """Начало периода в UTC по игровым суткам (00:00 МСК). Для 'all' возвращает None."""
    if period == "all":
        return None
    today = gameday.game_day(now)
    if period == "today":
        return gameday.day_start(today)
    if period == "7d":
        return gameday.day_start(today - timedelta(days=6))
    if period == "30d":
        return gameday.day_start(today - timedelta(days=29))
    raise ValueError(f"unknown period: {period}")


async def _fetch_address_balance_nano(address: str, network: str) -> int:
    """Один запрос getAddressBalance в toncenter v2. При любой ошибке бросает ToncenterError."""
    base = td.TONCENTER_TESTNET if network == "testnet" else td.TONCENTER_MAINNET
    headers = {"X-API-Key": app_settings.toncenter_api_key} if app_settings.toncenter_api_key else {}
    try:
        async with httpx.AsyncClient(timeout=ONCHAIN_TIMEOUT_SEC) as client:
            r = await client.get(f"{base}/getAddressBalance", params={"address": address}, headers=headers)
            r.raise_for_status()
            data = r.json()
    except Exception as e:
        raise td.ToncenterError(f"toncenter balance failed: {type(e).__name__}") from e
    if not isinstance(data, dict) or not data.get("ok") or data.get("result") is None:
        raise td.ToncenterError("toncenter balance bad response")
    try:
        return int(data["result"])
    except (TypeError, ValueError) as e:
        raise td.ToncenterError("toncenter balance not an int") from e


def _resolve_wallets(
    dep_cfg: Any, pay_cfg: Any, network: str
) -> list[tuple[str, str, str]]:
    """Список (key, label_ru, raw_address) без дублей. Адреса используются только внутри сервера."""
    testnet = network == "testnet"
    dep_raw = pay_raw = None
    if isinstance(dep_cfg, dict) and dep_cfg.get("project_address"):
        try:
            dep_raw = normalize_address(str(dep_cfg["project_address"]), testnet=testnet)[0]
        except WalletError:
            logger.warning("kassa: invalid deposit project_address in settings")
    if isinstance(pay_cfg, dict) and pay_cfg.get("payout_wallet"):
        try:
            pay_raw = normalize_address(str(pay_cfg["payout_wallet"]), testnet=testnet)[0]
        except WalletError:
            logger.warning("kassa: invalid payout_wallet in settings")

    if dep_raw and pay_raw:
        if dep_raw == pay_raw:
            return [("shared", "Кошелёк проекта", dep_raw)]
        return [
            ("deposit", "Кошелёк пополнений", dep_raw),
            ("payout", "Кошелёк выплат", pay_raw),
        ]
    if dep_raw:
        return [("deposit", "Кошелёк пополнений", dep_raw)]
    if pay_raw:
        return [("payout", "Кошелёк выплат", pay_raw)]
    return []


async def get_onchain_balances(
    session: AsyncSession, *, refresh: bool = False, now: datetime | None = None
) -> tuple[dict[str, Any], Decimal | None]:
    """Реальные балансы кошельков проекта из toncenter с кэшем 60 с. Никогда не падает."""
    wallet_cfg = await get_setting(session, "ton_wallet") or {}
    network = str(wallet_cfg.get("network") or "mainnet")
    dep_cfg = await get_setting(session, "ton_deposits") or {}
    pay_cfg = await get_setting(session, "ton_payouts") or {}

    targets = _resolve_wallets(dep_cfg, pay_cfg, network)
    if not targets:
        return (
            {
                "status": "unconfigured",
                "network": network,
                "total_ton": None,
                "wallets": [],
                "fetched_at": None,
                "cached": False,
                "note": "Кошельки проекта не указаны в настройках экономики.",
            },
            None,
        )

    cache_key = (network, tuple((k, raw) for k, _, raw in targets))
    mono = time.monotonic()
    if not refresh and cache_key in _onchain_cache:
        ts, cached_payload = _onchain_cache[cache_key]
        if mono - ts < ONCHAIN_CACHE_TTL_SEC:
            out = {**cached_payload, "cached": True}
            return out, _d(cached_payload["total_ton"]) if cached_payload["total_ton"] is not None else None

    wallets_out: list[dict[str, Any]] = []
    total = ZERO
    try:
        for key, label, raw in targets:
            nano = await _fetch_address_balance_nano(raw, network)
            bal = _nano_to_ton(nano)
            total += bal
            wallets_out.append({"key": key, "label": label, "balance_ton": _fmt_ton(bal)})
    except td.ToncenterError as e:
        logger.warning("kassa: onchain balance unavailable: %s", e)
        return (
            {
                "status": "unavailable",
                "network": network,
                "total_ton": None,
                "wallets": [],
                "fetched_at": None,
                "cached": False,
                "note": "Не удалось получить баланс кошельков из toncenter. Резерв посчитан по учёту БД.",
            },
            None,
        )

    fetched_at = (now or gameday.now_utc()).isoformat()
    payload = {
        "status": "ok",
        "network": network,
        "total_ton": _fmt_ton(total),
        "wallets": wallets_out,
        "fetched_at": fetched_at,
        "cached": False,
        "note": None,
    }
    _onchain_cache[cache_key] = (mono, payload)
    return payload, total


async def _ledger_sums_by_type(
    session: AsyncSession,
    *,
    operation_type: str,
    balance_types: tuple[str, ...],
    since: datetime | None,
) -> dict[str, Decimal]:
    q = (
        select(BalanceHistory.balance_type, func.coalesce(func.sum(BalanceHistory.amount), 0))
        .where(
            BalanceHistory.operation_type == operation_type,
            BalanceHistory.balance_type.in_(balance_types),
        )
        .group_by(BalanceHistory.balance_type)
    )
    if since is not None:
        q = q.where(BalanceHistory.created_at >= since)
    rows = (await session.execute(q)).all()
    out = {bt: ZERO for bt in balance_types}
    for bt, amt in rows:
        out[str(bt)] = _d(amt)
    return out


async def build_summary(
    session: AsyncSession,
    *,
    period: Period = "7d",
    refresh: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Полная финансовая сводка Кассы для владельца."""
    cur = now or gameday.now_utc()
    since = period_start_utc(period, cur)

    # ── 1. Деньги (потоки за период + остаток по БД за всё время + блокчейн) ──
    all_deposits = _d(
        await session.scalar(
            select(func.coalesce(func.sum(BalanceHistory.amount), 0)).where(
                BalanceHistory.operation_type == "credit",
                BalanceHistory.balance_type == "ton_deposit",
            )
        )
    )
    all_withdrawals_paid = _d(
        await session.scalar(
            select(func.coalesce(func.sum(WithdrawRequest.amount), 0)).where(
                WithdrawRequest.status == "paid"
            )
        )
    )
    internal_balance = all_deposits - all_withdrawals_paid

    if since is None:
        period_deposits = all_deposits
        period_withdrawals_paid = all_withdrawals_paid
    else:
        period_deposits = _d(
            await session.scalar(
                select(func.coalesce(func.sum(BalanceHistory.amount), 0)).where(
                    BalanceHistory.operation_type == "credit",
                    BalanceHistory.balance_type == "ton_deposit",
                    BalanceHistory.created_at >= since,
                )
            )
        )
        paid_ts = func.coalesce(WithdrawRequest.paid_at, WithdrawRequest.reviewed_at, WithdrawRequest.created_at)
        period_withdrawals_paid = _d(
            await session.scalar(
                select(func.coalesce(func.sum(WithdrawRequest.amount), 0)).where(
                    WithdrawRequest.status == "paid",
                    paid_ts >= since,
                )
            )
        )
    net_flow = period_deposits - period_withdrawals_paid

    onchain_payload, onchain_total = await get_onchain_balances(session, refresh=refresh, now=cur)
    diff_ton = (onchain_total - internal_balance) if onchain_total is not None else None

    # ── 2. Доход проекта и выплаты игрокам за период ──
    task_comm_q = select(func.coalesce(func.sum(Task.creator_commission_nano), 0)).where(
        Task.creator_commission_nano.is_not(None),
        Task.creator_commission_nano > 0,
        Task.status != "draft",
    )
    if since is not None:
        task_comm_q = task_comm_q.where(Task.created_at >= since)
    task_commissions = _nano_to_ton(await session.scalar(task_comm_q))

    partner_q = select(func.coalesce(func.sum(TaskPurchase.fee_nano), 0))
    if since is not None:
        partner_q = partner_q.where(TaskPurchase.created_at >= since)
    partner_fees = _nano_to_ton(await session.scalar(partner_q))

    ads_q = select(func.coalesce(func.sum(CityAd.revenue_nano), 0)).where(CityAd.revenue_nano > 0)
    if since is not None:
        ads_ts = func.coalesce(CityAd.moderated_at, CityAd.created_at)
        ads_q = ads_q.where(ads_ts >= since)
    city_ads_rev = _nano_to_ton(await session.scalar(ads_q))

    arena_q = select(func.coalesce(func.sum(ArenaRoom.commission_nano), 0)).where(
        ArenaRoom.status == "finished",
        ArenaRoom.commission_nano.is_not(None),
        ArenaRoom.commission_nano > 0,
    )
    if since is not None:
        arena_ts = func.coalesce(ArenaRoom.finished_at, ArenaRoom.created_at)
        arena_q = arena_q.where(arena_ts >= since)
    arena_comm = _nano_to_ton(await session.scalar(arena_q))

    debits = await _ledger_sums_by_type(
        session, operation_type="debit", balance_types=("upgrade_burn",), since=since
    )
    upgrade_burn = debits["upgrade_burn"]

    income_total = task_commissions + partner_fees + city_ads_rev + arena_comm + upgrade_burn

    payout_types = ("miner", "daily", "prize_wheel", "promo", "achievement", "tower_prize")
    credits = await _ledger_sums_by_type(
        session, operation_type="credit", balance_types=payout_types, since=since
    )
    platform_tasks_q = select(func.coalesce(func.sum(Task.platform_payout_nano), 0)).where(
        Task.platform_payout_nano.is_not(None),
        Task.platform_payout_nano > 0,
        Task.status != "draft",
    )
    if since is not None:
        platform_tasks_q = platform_tasks_q.where(Task.created_at >= since)
    platform_tasks = _nano_to_ton(await session.scalar(platform_tasks_q))

    payouts_total = sum(credits.values(), ZERO) + platform_tasks
    net_economy = income_total - payouts_total

    # ── 3. Обязательства (текущий снимок) ──
    user_balances = _d(await session.scalar(select(func.coalesce(func.sum(User.balance), 0))))

    w_open_row = (
        await session.execute(
            select(func.count(WithdrawRequest.id), func.coalesce(func.sum(WithdrawRequest.amount), 0)).where(
                WithdrawRequest.status.in_(OPEN_STATUSES)
            )
        )
    ).one()
    withdraw_pending_count = int(w_open_row[0] or 0)
    withdraw_holds = _d(w_open_row[1])

    task_escrow = _d(
        await session.scalar(
            select(func.coalesce(func.sum(Task.budget_locked), 0)).where(
                Task.status.in_(("active", "paused", "pending_approval")),
                Task.budget_locked > 0,
            )
        )
    )
    arena_holds = _nano_to_ton(
        await session.scalar(
            select(func.coalesce(func.sum(ArenaEntry.held_nano), 0)).where(ArenaEntry.status == "held")
        )
    )
    ad_hold_expr = CityAd.paid_nano - CityAd.refunded_nano - CityAd.revenue_nano
    city_ads_holds = _nano_to_ton(
        await session.scalar(
            select(func.coalesce(func.sum(case((ad_hold_expr > 0, ad_hold_expr), else_=0)), 0)).where(
                CityAd.status == "pending"
            )
        )
    )
    miner_pending = _d(
        await session.scalar(
            select(func.coalesce(func.sum(Miner.pending_reward), 0)).where(Miner.pending_reward > 0)
        )
    )
    achievements_pending = _d(
        await session.scalar(
            select(func.coalesce(func.sum(AchievementAward.ton), 0)).where(AchievementAward.status == "pending")
        )
    )
    tower_prizes_unpaid = _d(
        await session.scalar(
            select(func.coalesce(func.sum(TowerMonthResult.amount), 0)).where(
                TowerMonthResult.status.in_(("pending", "flagged"))
            )
        )
    )
    liabilities_total = (
        user_balances
        + withdraw_holds
        + task_escrow
        + arena_holds
        + city_ads_holds
        + miner_pending
        + achievements_pending
        + tower_prizes_unpaid
    )

    # ── 4. Очереди (текущий снимок) ──
    wl_cfg = wlimits.merged(await get_setting(session, wlimits.KEY))
    review_threshold = wlimits.parse_ton(wl_cfg.get("review_threshold_ton", "0"), "review_threshold_ton")
    if review_threshold > 0 and withdraw_pending_count > 0:
        withdraw_large_count = int(
            await session.scalar(
                select(func.count(WithdrawRequest.id)).where(
                    WithdrawRequest.status.in_(OPEN_STATUSES),
                    WithdrawRequest.amount >= review_threshold,
                )
            )
            or 0
        )
    else:
        withdraw_large_count = 0

    dep_unmatched_row = (
        await session.execute(
            select(func.count(TonDeposit.id), func.coalesce(func.sum(TonDeposit.amount_ton), 0)).where(
                TonDeposit.status.in_(("unmatched", "below_min"))
            )
        )
    ).one()
    deposits_unmatched_count = int(dep_unmatched_row[0] or 0)
    deposits_unmatched_ton = _d(dep_unmatched_row[1])

    # ── 5. Резерв к ориентиру 110% (только отображение, без блокировок) ──
    if onchain_payload["status"] == "ok" and onchain_total is not None:
        reserve_source = "onchain"
        reserve_base = onchain_total
    else:
        reserve_source = "internal"
        reserve_base = internal_balance

    if liabilities_total > 0:
        ratio_dec = (reserve_base / liabilities_total * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        ratio_pct: float | None = float(ratio_dec)
        if ratio_dec >= RESERVE_TARGET_PCT:
            reserve_status = "ok"
        elif ratio_dec >= Decimal("100"):
            reserve_status = "warn"
        else:
            reserve_status = "low"
    else:
        ratio_pct = None
        reserve_status = "no_liabilities"

    return {
        "period": period,
        "period_start": since.isoformat() if since is not None else None,
        "generated_at": cur.isoformat(),
        "money": {
            "deposits_ton": _fmt_ton(period_deposits),
            "withdrawals_paid_ton": _fmt_ton(period_withdrawals_paid),
            "net_flow_ton": _fmt_ton(net_flow),
            "all_time_deposits_ton": _fmt_ton(all_deposits),
            "all_time_withdrawals_paid_ton": _fmt_ton(all_withdrawals_paid),
            "internal_balance_ton": _fmt_ton(internal_balance),
            "onchain_balance_ton": _fmt_ton(onchain_total),
            "diff_ton": _fmt_ton(diff_ton),
            "onchain": onchain_payload,
        },
        "income": {
            "task_commissions_ton": _fmt_ton(task_commissions),
            "partner_fees_ton": _fmt_ton(partner_fees),
            "city_ads_ton": _fmt_ton(city_ads_rev),
            "arena_commission_ton": _fmt_ton(arena_comm),
            "upgrade_burn_ton": _fmt_ton(upgrade_burn),
            "total_ton": _fmt_ton(income_total),
        },
        "payouts": {
            "miner_ton": _fmt_ton(credits["miner"]),
            "daily_ton": _fmt_ton(credits["daily"]),
            "prize_wheel_ton": _fmt_ton(credits["prize_wheel"]),
            "promo_ton": _fmt_ton(credits["promo"]),
            "achievement_ton": _fmt_ton(credits["achievement"]),
            "tower_prize_ton": _fmt_ton(credits["tower_prize"]),
            "platform_tasks_ton": _fmt_ton(platform_tasks),
            "total_ton": _fmt_ton(payouts_total),
        },
        "net_economy_ton": _fmt_ton(net_economy),
        "liabilities": {
            "user_balances_ton": _fmt_ton(user_balances),
            "withdraw_holds_ton": _fmt_ton(withdraw_holds),
            "task_escrow_ton": _fmt_ton(task_escrow),
            "arena_holds_ton": _fmt_ton(arena_holds),
            "city_ads_holds_ton": _fmt_ton(city_ads_holds),
            "miner_pending_ton": _fmt_ton(miner_pending),
            "achievements_pending_ton": _fmt_ton(achievements_pending),
            "tower_prizes_unpaid_ton": _fmt_ton(tower_prizes_unpaid),
            "total_ton": _fmt_ton(liabilities_total),
        },
        "queues": {
            "withdraw_pending_count": withdraw_pending_count,
            "withdraw_pending_ton": _fmt_ton(withdraw_holds),
            "withdraw_large_count": withdraw_large_count,
            "withdraw_large_threshold_ton": _fmt_ton(review_threshold),
            "deposits_unmatched_count": deposits_unmatched_count,
            "deposits_unmatched_ton": _fmt_ton(deposits_unmatched_ton),
        },
        "reserve": {
            "target_pct": int(RESERVE_TARGET_PCT),
            "ratio_pct": ratio_pct,
            "status": reserve_status,
            "source": reserve_source,
            "base_ton": _fmt_ton(reserve_base),
            "liabilities_ton": _fmt_ton(liabilities_total),
        },
    }
