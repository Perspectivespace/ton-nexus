"""Withdraw requests — hold on request; payout via TON Connect (services/ton_payouts), reject refunds.

pending -> sending (payload issued to the owner's payout wallet) -> paid (outgoing tx seen on chain,
or verified by hash, or owner-only «без проверки») | rejected (hold refunded).

Лимиты на игрока (настройка `withdraw_limits`, 0 — выключено): максимум за заявку, сумма за сутки по Москве
и пауза между заявками. В суточную сумму и в паузу входят все заявки, кроме отклонённых (pending, sending,
paid): отклонённая вернула деньги и паузу не запускает.

«Только на привязанный кошелёк» (та же настройка, по умолчанию вкл): адрес заявки должен быть адресом кошелька,
привязанного через TON Connect. Адреса сравниваются по сырой форме (`0:hex`), так что UQ, EQ и сырой вид одного
кошелька — один и тот же адрес. В заявку пишется адрес привязанного кошелька в его каноническом виде.
Адрес записан в заявке при создании: если игрок перепривязал кошелёк, пока заявка открыта,
заявка идёт на прежний адрес (его и подтвердил игрок, выплата подписывается по адресу заявки).

Метка ручной проверки (`list_pending`, только для Кассы): открытая заявка от порога `review_threshold_ton`
включительно. Считается при показе очереди по текущему порогу, в заявке ничего не хранится: владелец поменял
порог — метки в очереди сразу пересчитались. 0 — метка выключена.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.wallet import UserWallet
from app.models.withdraw import OPEN_STATUSES, WithdrawRequest
from app.services import balance as balance_svc
from app.services import gameday
from app.services import withdraw_limits as limits_cfg
from app.services.economy import dec, get_setting
from app.services.roles import is_admin, is_platform_owner
from app.services.ton_wallet import WalletError, active_wallet, normalize_address


class WithdrawError(Exception):
    pass


class WithdrawPermissionError(WithdrawError):
    pass


class WithdrawStateError(WithdrawError):
    pass


class WithdrawLimitError(WithdrawError):
    """Заявка не проходит лимит вывода. `code` стабилен (для тестов и будущего экрана), текст — для игрока."""

    def __init__(self, code: str, message: str, status: int = 400):
        self.code = code
        self.status = status  # HTTP: 400 — сумма заявки, 429 — «подождите» (как у тикетов)
        super().__init__(message)


_TON_RE = re.compile(r"^(UQ|EQ)[A-Za-z0-9_-]{46}$")


RECENT_LIMIT = 5  # прошлых заявок игрока в подтверждении крупной выплаты


@dataclass
class RecentWithdraw:
    """Прошлая заявка того же игрока — для подтверждения крупной выплаты в Кассе."""

    id: int
    amount: Decimal
    status: str
    created_at: datetime


@dataclass
class ReviewInfo:
    """Сведения для ручной проверки (только Касса, игроку не отдаются)."""

    needs_review: bool = False
    review_threshold: Decimal = Decimal(0)
    # кошелёк, привязанный у игрока сейчас (может отличаться от адреса заявки, если игрок перепривязал)
    linked_wallet_address: str | None = None
    linked_wallet_linked_at: datetime | None = None
    linked_wallet_matches: bool | None = None  # None — кошелёк не привязан
    wallet_changes: int = 0  # сколько раз игрок отвязывал или менял кошелёк
    user_created_at: datetime | None = None
    recent: list[RecentWithdraw] | None = None


@dataclass
class WithdrawView:
    id: int
    user_id: int
    amount: Decimal
    wallet_address: str
    status: str
    admin_note: str | None
    created_at: datetime
    reviewed_at: datetime | None
    payout_started_at: datetime | None = None
    tx_hash: str | None = None
    paid_at: datetime | None = None
    user_telegram_id: int | None = None
    username: str | None = None
    first_name: str | None = None
    review: ReviewInfo | None = None


def _view(w: WithdrawRequest, user: User | None = None) -> WithdrawView:
    return WithdrawView(
        id=w.id,
        user_id=w.user_id,
        amount=Decimal(w.amount),
        wallet_address=w.wallet_address,
        status=w.status,
        admin_note=w.admin_note,
        created_at=w.created_at,
        reviewed_at=w.reviewed_at,
        payout_started_at=w.payout_started_at,
        tx_hash=w.tx_hash,
        paid_at=w.paid_at,
        user_telegram_id=user.telegram_id if user else None,
        username=user.username if user else None,
        first_name=user.first_name if user else None,
    )


async def min_withdraw(session: AsyncSession) -> Decimal:
    """Минимальная сумма вывода — та же, что проверяет create_request."""
    return dec((await get_setting(session, "min_withdraw_ton"))["ton"])


def is_valid_wallet(addr: str) -> bool:
    return bool(_TON_RE.match(addr.strip()))


def _validate_wallet(addr: str) -> str:
    addr = addr.strip()
    if not _TON_RE.match(addr):
        raise WithdrawError("Неверный адрес TON")
    return addr


def _linked_only_address(addr: str) -> str:
    """Адрес из заявки в режиме «только привязанный»: любая форма TON (UQ, EQ, сырая) → сырой вид для сравнения."""
    try:
        return normalize_address(addr)[0]
    except WalletError:
        raise WithdrawError("Неверный адрес TON") from None


async def _linked_wallet_address(session: AsyncSession, *, user_id: int, typed_raw: str) -> str:
    """Адрес привязанного кошелька игрока; ошибка, если кошелька нет или заявка идёт на другой адрес."""
    linked = await active_wallet(session, user_id)
    if linked is None:
        raise WithdrawLimitError("no_linked_wallet", "Чтобы вывести TON, сначала привяжите кошелёк в Профиле")
    if linked.address_raw != typed_raw:
        raise WithdrawLimitError("wallet_mismatch", "Вывод возможен только на привязанный кошелёк")
    return linked.address


async def user_limits(session: AsyncSession) -> limits_cfg.UserLimits:
    return limits_cfg.user_limits(await get_setting(session, limits_cfg.KEY))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _ton(d: Decimal) -> str:
    return limits_cfg.fmt(Decimal(d))


async def _check_user_limits(
    session: AsyncSession, *, user_id: int, amount: Decimal, lim: limits_cfg.UserLimits, now: datetime
) -> None:
    """Пауза и сумма за сутки. Вызывать под блокировкой строки пользователя: две заявки не пройдут обе."""
    if lim.cooldown_hours > 0:
        until = cooldown_until(await last_counted_at(session, user_id), lim.cooldown_hours)
        if until is not None:
            wait = until - now
            if wait > timedelta(0):
                mins = -(-int(wait.total_seconds()) // 60)  # вверх до минуты
                h, m = divmod(mins, 60)
                hours = lim.cooldown_hours
                raise WithdrawLimitError(
                    "cooldown",
                    f"Между заявками на вывод нужна пауза {hours} ч. Новую можно создать через {h} ч {m} мин",
                    429,
                )
    if lim.daily_per_user > 0:
        used = await used_today(session, user_id, now)
        if used + amount > lim.daily_per_user:
            cap = _ton(lim.daily_per_user)
            left = _ton(max(lim.daily_per_user - used, Decimal(0)))
            raise WithdrawLimitError(
                "daily_cap",
                f"Лимит вывода в сутки — {cap} TON, сегодня можно ещё {left} TON. Сутки заканчиваются в 00:00 по Москве",
                429,
            )


async def last_counted_at(session: AsyncSession, user_id: int) -> datetime | None:
    """Время последней заявки игрока, которая считается в лимитах (все, кроме отклонённых)."""
    last = await session.scalar(
        select(func.max(WithdrawRequest.created_at)).where(
            WithdrawRequest.user_id == user_id, WithdrawRequest.status != "rejected"
        )
    )
    return _aware(last) if last is not None else None


def cooldown_until(last: datetime | None, cooldown_hours: int) -> datetime | None:
    """Когда закончится пауза после последней засчитанной заявки; None — паузы нет (выключена или заявок не было)."""
    if cooldown_hours <= 0 or last is None:
        return None
    return _aware(last) + timedelta(hours=cooldown_hours)


async def used_today(session: AsyncSession, user_id: int, now: datetime) -> Decimal:
    """Сумма засчитанных заявок игрока за текущие сутки по Москве (МСК)."""
    used = await session.scalar(
        select(func.coalesce(func.sum(WithdrawRequest.amount), 0)).where(
            WithdrawRequest.user_id == user_id,
            WithdrawRequest.status != "rejected",
            WithdrawRequest.created_at >= gameday.day_start_of(now),
        )
    )
    return Decimal(used or 0)


@dataclass
class PlayerLimits:
    """Условия вывода для формы игрока: настройки владельца плюс рассчитанное для этого игрока."""

    min_ton: Decimal
    linked_wallet_only: bool
    max_per_request: Decimal  # 0 — без ограничения
    daily_per_user: Decimal  # 0 — без ограничения
    remaining_today: Decimal | None  # None — суточный лимит выключен
    cooldown_until: datetime | None  # конец паузы, если она ещё идёт
    day_reset_at: datetime  # ближайшие 00:00 МСК
    now: datetime


async def player_limits(session: AsyncSession, *, user_id: int, now: datetime | None = None) -> PlayerLimits:
    """Те же лимиты и тот же подсчёт заявок, что в `create_request`: форма показывает то, что проверит сервер."""
    now = _aware(now) if now else gameday.now_utc()
    lim = await user_limits(session)
    remaining = None
    if lim.daily_per_user > 0:
        remaining = max(lim.daily_per_user - await used_today(session, user_id, now), Decimal(0))
    until = cooldown_until(await last_counted_at(session, user_id), lim.cooldown_hours)
    if until is not None and until <= now:
        until = None
    return PlayerLimits(
        min_ton=await min_withdraw(session),
        linked_wallet_only=lim.linked_wallet_only,
        max_per_request=lim.max_per_request,
        daily_per_user=lim.daily_per_user,
        remaining_today=remaining,
        cooldown_until=until,
        day_reset_at=gameday.next_reset(now),
        now=now,
    )



async def create_request(
    session: AsyncSession,
    *,
    user: User,
    amount: Decimal,
    wallet_address: str,
    now: datetime | None = None,
) -> WithdrawView:
    if user.is_banned:
        raise WithdrawError("Аккаунт заблокирован")
    if amount <= 0:
        raise WithdrawError("Сумма должна быть больше 0")

    min_w = await min_withdraw(session)
    if amount < min_w:
        raise WithdrawError(f"Минимальный вывод — {min_w} TON")
    lim = await user_limits(session)
    if lim.max_per_request > 0 and amount > lim.max_per_request:
        max_ton = _ton(lim.max_per_request)
        raise WithdrawLimitError("max_per_request", f"Максимум за одну заявку — {max_ton} TON")

    # режим «только привязанный»: формат любой (UQ, EQ, сырой), сравнение — после блокировки игрока
    typed_raw = _linked_only_address(wallet_address) if lim.linked_wallet_only else None
    wallet = "" if lim.linked_wallet_only else _validate_wallet(wallet_address)

    # Блокируем пользователя до проверки «уже есть заявка»: две параллельные заявки не пройдут обе.
    await balance_svc.get_user_for_update(session, user.id)
    if typed_raw is not None:
        wallet = await _linked_wallet_address(session, user_id=user.id, typed_raw=typed_raw)
    pending = await session.scalar(
        select(WithdrawRequest.id).where(
            WithdrawRequest.user_id == user.id,
            WithdrawRequest.status.in_(OPEN_STATUSES),
        )
    )
    if pending:
        raise WithdrawStateError("У вас уже есть открытая заявка на вывод")
    await _check_user_limits(session, user_id=user.id, amount=amount, lim=lim, now=_aware(now) if now else gameday.now_utc())

    # сначала заявка, чтобы строка журнала ссылалась на неё (история баланса показывает статус вывода);
    # при нехватке средств debit бросает исключение и транзакция откатывается вместе с заявкой
    req = WithdrawRequest(
        user_id=user.id,
        amount=amount,
        wallet_address=wallet,
        status="pending",
    )
    session.add(req)
    await session.flush()

    await balance_svc.debit(
        session,
        user_id=user.id,
        amount=amount,
        balance_type="withdraw",
        description="Заявка на вывод (hold)",
        reference_type="withdraw",
        reference_id=req.id,
    )
    return _view(req)


async def list_mine(
    session: AsyncSession, *, user_id: int, limit: int = 50
) -> list[WithdrawView]:
    result = await session.execute(
        select(WithdrawRequest)
        .where(WithdrawRequest.user_id == user_id)
        .order_by(WithdrawRequest.created_at.desc())
        .limit(min(limit, 100))
    )
    return [_view(w) for w in result.scalars().all()]


async def review_threshold(session: AsyncSession) -> Decimal:
    """Текущий порог ручной проверки. Настройки нет — умолчание."""
    try:
        value = await get_setting(session, limits_cfg.KEY)
    except (KeyError, ValueError):
        value = None
    return limits_cfg.review_threshold(value)


def _raw_or_none(addr: str | None) -> str | None:
    if not addr:
        return None
    try:
        return normalize_address(addr)[0]
    except WalletError:
        return None


async def _review_infos(
    session: AsyncSession, rows: list[tuple[WithdrawRequest, User]]
) -> dict[int, ReviewInfo]:
    """Метка и сведения для проверки по каждой открытой заявке. Три запроса на всю очередь, без N+1."""
    threshold = await review_threshold(session)
    user_ids = sorted({w.user_id for w, _ in rows})
    if not user_ids:
        return {}

    # все привязки кошелька игроков очереди: активная и закрытые (сколько раз меняли)
    wallets: dict[int, list[UserWallet]] = {}
    for uw in (await session.scalars(select(UserWallet).where(UserWallet.user_id.in_(user_ids)))).all():
        wallets.setdefault(uw.user_id, []).append(uw)

    open_ids = {w.id for w, _ in rows}
    history: dict[int, list[WithdrawRequest]] = {}
    for r in (await session.scalars(
        select(WithdrawRequest)
        .where(WithdrawRequest.user_id.in_(user_ids), WithdrawRequest.id.not_in(open_ids))
        .order_by(WithdrawRequest.created_at.desc(), WithdrawRequest.id.desc())
    )).all():
        bucket = history.setdefault(r.user_id, [])
        if len(bucket) < RECENT_LIMIT:
            bucket.append(r)

    out: dict[int, ReviewInfo] = {}
    for w, u in rows:
        links = wallets.get(w.user_id, [])
        active = next((x for x in links if x.unlinked_at is None), None)
        req_raw = _raw_or_none(w.wallet_address)
        matches = None if active is None else (req_raw is not None and active.address_raw == req_raw)
        out[w.id] = ReviewInfo(
            needs_review=limits_cfg.needs_review(Decimal(w.amount), threshold),
            review_threshold=threshold,
            linked_wallet_address=active.address if active else None,
            linked_wallet_linked_at=active.linked_at if active else None,
            linked_wallet_matches=matches,
            wallet_changes=sum(1 for x in links if x.unlinked_at is not None),
            user_created_at=u.created_at,
            recent=[
                RecentWithdraw(id=r.id, amount=Decimal(r.amount), status=r.status, created_at=r.created_at)
                for r in history.get(w.user_id, [])
            ],
        )
    return out


async def list_pending(
    session: AsyncSession, *, limit: int = 100
) -> list[WithdrawView]:
    """Открытые заявки (ждут выплаты или отправляются) с пользователем и сведениями для ручной проверки — для Кассы."""
    rows = (await session.execute(
        select(WithdrawRequest, User)
        .join(User, User.id == WithdrawRequest.user_id)
        .where(WithdrawRequest.status.in_(OPEN_STATUSES))
        .order_by(WithdrawRequest.created_at.asc())
        .limit(min(limit, 200))
    )).all()
    infos = await _review_infos(session, rows)
    views = []
    for w, u in rows:
        v = _view(w, u)
        v.review = infos.get(w.id)
        views.append(v)
    return views


async def get_view(session: AsyncSession, request_id: int) -> WithdrawView | None:
    row = (await session.execute(
        select(WithdrawRequest, User).join(User, User.id == WithdrawRequest.user_id).where(WithdrawRequest.id == request_id)
    )).first()
    return _view(row[0], row[1]) if row else None


async def review(
    session: AsyncSession,
    *,
    actor: User,
    request_id: int,
    approve: bool,
    note: str | None = None,
    allow_sending: bool = False,
) -> WithdrawView:
    """approve=True — «отметить выплаченной без проверки»: только владелец и только с заметкой.

    Обычная выплата закрывается проверкой сети (services/ton_payouts). Отклонение возвращает холд;
    заявку в статусе sending отклоняет только ton_payouts.reject после проверки сети (allow_sending).
    """
    if not is_platform_owner(actor) and not is_admin(actor):
        raise WithdrawPermissionError("owner or admin required")
    note = (note or "").strip() or None

    # Заявка под блокировкой и перечитана: второе нажатие «Отклонить»/«Выплачено» ждёт первое
    # и видит уже изменённый статус — возврат не начисляется дважды.
    req = await session.scalar(
        select(WithdrawRequest)
        .where(WithdrawRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    allowed = OPEN_STATUSES if (approve or allow_sending) else ("pending",)
    if not req or req.status not in allowed:
        if req and req.status == "sending":
            raise WithdrawStateError("payout in progress")
        raise WithdrawStateError("request not pending")
    if approve:
        if not is_platform_owner(actor):
            raise WithdrawPermissionError("only the owner can mark paid without proof")
        if not note:
            raise WithdrawError("note required to mark paid without proof")

    now = datetime.now(timezone.utc)
    req.reviewed_by_telegram_id = actor.telegram_id
    req.reviewed_at = now

    if approve:
        req.status = "paid"
        req.paid_at = now
        req.admin_note = f"Без проверки: {note}"
    else:
        req.admin_note = note
        req.status = "rejected"
        await balance_svc.credit(
            session,
            user_id=req.user_id,
            amount=Decimal(req.amount),
            balance_type="withdraw",
            description=f"Отмена вывода #{req.id}",
            reference_type="withdraw",
            reference_id=req.id,
        )

    await session.flush()
    return _view(req)
