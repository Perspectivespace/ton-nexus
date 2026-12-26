"""Withdraw HTTP API."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import ton_deposits as td
from app.services import ton_payouts as payouts
from app.services import withdraw as w_svc
from app.services import withdraw_alerts
from app.services.balance import InsufficientBalanceError
from app.services.roles import is_admin, is_platform_owner
from app.services.withdraw import (
    WithdrawError,
    WithdrawLimitError,
    WithdrawPermissionError,
    WithdrawStateError,
)

router = APIRouter(prefix="/withdraw", tags=["withdraw"])


class CreateBody(BaseModel):
    amount: Decimal = Field(gt=0)
    wallet_address: str = Field(min_length=10, max_length=128)


class ReviewBody(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)
    # approve=True закрывает заявку без доказательства перевода: только владелец, явно и с заметкой
    unverified: bool = False


class VerifyHashBody(BaseModel):
    tx_hash: str = Field(min_length=10, max_length=200)


class WithdrawOut(BaseModel):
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


def _out(v: w_svc.WithdrawView) -> WithdrawOut:
    return WithdrawOut(
        id=v.id,
        user_id=v.user_id,
        amount=v.amount,
        wallet_address=v.wallet_address,
        status=v.status,
        admin_note=v.admin_note,
        created_at=v.created_at,
        reviewed_at=v.reviewed_at,
        payout_started_at=v.payout_started_at,
        tx_hash=v.tx_hash,
        paid_at=v.paid_at,
        user_telegram_id=v.user_telegram_id,
        username=v.username,
        first_name=v.first_name,
    )


def _staff(user: User) -> None:
    if not is_platform_owner(user) and not is_admin(user):
        raise HTTPException(status_code=403, detail="owner or admin required")


def _payout_http(e: payouts.PayoutError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


@router.post("", response_model=WithdrawOut)
async def create_withdraw(
    body: CreateBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        v = await w_svc.create_request(
            db, user=user, amount=body.amount, wallet_address=body.wallet_address
        )
        await db.commit()
        # оповещение только после commit: при откате транзакции в чат ничего не уходит
        await withdraw_alerts.notify_new_request(db, v, user)
        return _out(v)
    except InsufficientBalanceError as e:
        raise HTTPException(status_code=402, detail=str(e)) from e
    except WithdrawStateError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except WithdrawLimitError as e:
        raise HTTPException(status_code=e.status, detail=str(e)) from e
    except WithdrawError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class LimitsOut(BaseModel):
    min_ton: Decimal
    # владелец включил «только на привязанный кошелёк»: форма не даёт вводить чужой адрес
    linked_wallet_only: bool = True
    # 0 — лимит выключен (форма эту часть не показывает)
    max_per_request_ton: Decimal = Decimal(0)
    daily_per_user_ton: Decimal = Decimal(0)
    # сколько ещё можно вывести сегодня из суточного лимита; null — суточный лимит выключен
    remaining_today_ton: Decimal | None = None
    # конец паузы, если она ещё идёт; иначе null
    cooldown_until: datetime | None = None
    # ближайшие 00:00 МСК — сброс суточного лимита
    day_reset_at: datetime | None = None
    # время сервера: форма считает «сегодня / завтра» по нему, а не по часам телефона
    server_now: datetime | None = None


@router.get("/limits", response_model=LimitsOut)
async def withdraw_limits(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Условия вывода для формы: минимум и лимиты, рассчитанные для этого игрока (как их проверит create_request)."""
    p = await w_svc.player_limits(db, user_id=user.id)
    return LimitsOut(
        min_ton=p.min_ton,
        linked_wallet_only=p.linked_wallet_only,
        max_per_request_ton=p.max_per_request,
        daily_per_user_ton=p.daily_per_user,
        remaining_today_ton=p.remaining_today,
        cooldown_until=p.cooldown_until,
        day_reset_at=p.day_reset_at,
        server_now=p.now,
    )


@router.get("/mine", response_model=list[WithdrawOut])
async def my_withdrawals(
    limit: int = Query(50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await w_svc.list_mine(db, user_id=user.id, limit=limit)
    await db.commit()
    return [_out(i) for i in items]


class RecentWithdrawOut(BaseModel):
    id: int
    amount: Decimal
    status: str
    created_at: datetime


class StaffWithdrawOut(WithdrawOut):
    """Заявка в очереди Кассы: плюс метка ручной проверки и сведения для неё. Игроку (`/mine`, создание) не отдаётся."""

    # сумма от порога «Всегда вручную от» включительно; считается при показе по текущему порогу
    needs_review: bool = False
    review_threshold_ton: Decimal = Decimal(0)
    linked_wallet_address: str | None = None
    linked_wallet_linked_at: datetime | None = None
    # null — кошелёк сейчас не привязан
    linked_wallet_matches: bool | None = None
    wallet_changes: int = 0
    user_created_at: datetime | None = None
    recent_withdrawals: list[RecentWithdrawOut] = []


def _staff_out(v: w_svc.WithdrawView) -> StaffWithdrawOut:
    base = _out(v).model_dump()
    r = v.review or w_svc.ReviewInfo()
    return StaffWithdrawOut(
        **base,
        needs_review=r.needs_review,
        review_threshold_ton=r.review_threshold,
        linked_wallet_address=r.linked_wallet_address,
        linked_wallet_linked_at=r.linked_wallet_linked_at,
        linked_wallet_matches=r.linked_wallet_matches,
        wallet_changes=r.wallet_changes,
        user_created_at=r.user_created_at,
        recent_withdrawals=[
            RecentWithdrawOut(id=x.id, amount=x.amount, status=x.status, created_at=x.created_at) for x in (r.recent or [])
        ],
    )


@router.get("/pending", response_model=list[StaffWithdrawOut])
async def pending_withdrawals(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _staff(user)
    items = await w_svc.list_pending(db)
    await db.commit()
    return [_staff_out(i) for i in items]


@router.get("/payout-config")
async def payout_config(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Кошелёк выплат для Кассы: подключённый в TON Connect кошелёк сверяется с ним до отправки."""
    _staff(user)
    cfg = await payouts.get_config(db)
    return {
        "enabled": cfg.enabled,
        "payout_wallet": cfg.wallet,
        "payout_wallet_raw": cfg.wallet_raw,
        "network": cfg.network,
        "is_owner": is_platform_owner(user),
    }


@router.get("/{request_id}/tx-payload")
async def payout_tx_payload(
    request_id: int,
    force: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Перевод для TON Connect; заявка переходит в «отправляется». Второй — только с force (владелец)."""
    try:
        out = await payouts.issue_payload(db, actor=user, request_id=request_id, force=force)
    except payouts.PayoutError as e:
        await db.commit()  # проверка сети могла закрыть заявку
        raise _payout_http(e) from e
    await db.commit()
    return out


@router.post("/{request_id}/check", response_model=WithdrawOut)
async def payout_check(request_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """«Проверить»: найти перевод этой заявки среди исходящих кошелька выплат."""
    _staff(user)
    try:
        await payouts.check(db, request_ids=[request_id])
    except td.ToncenterError as e:
        raise HTTPException(status_code=503, detail="Не удалось проверить сеть — повторите позже") from e
    await db.commit()
    v = await w_svc.get_view(db, request_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    return _out(v)


@router.post("/{request_id}/verify-hash", response_model=WithdrawOut)
async def payout_verify_hash(
    request_id: int,
    body: VerifyHashBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Запасной путь: владелец вставляет хеш перевода, сервер проверяет его через toncenter."""
    try:
        await payouts.verify_hash(db, actor=user, request_id=request_id, tx_hash=body.tx_hash)
    except payouts.PayoutError as e:
        raise _payout_http(e) from e
    await db.commit()
    return _out(await w_svc.get_view(db, request_id))


_REVIEW_RU = {
    "owner or admin required": "Только владелец или админ",
    "only the owner can mark paid without proof": "Отметить без проверки может только владелец",
    "note required to mark paid without proof": "Нужна заметка: как и когда выплачено",
    "payout in progress": "Перевод уже отправляется — сначала «Проверить»",
    "request not pending": "Заявка уже закрыта",
}


def _ru(e: Exception) -> str:
    return _REVIEW_RU.get(str(e), str(e))


@router.post("/{request_id}/review", response_model=WithdrawOut)
async def review_withdraw(
    request_id: int,
    body: ReviewBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.approve and not body.unverified:
        raise HTTPException(
            status_code=400,
            detail="Выплата подтверждается переводом из Кассы или по хешу; без проверки — только явно (unverified)",
        )
    try:
        if body.approve:
            v = await w_svc.review(db, actor=user, request_id=request_id, approve=True, note=body.note)
        else:
            await payouts.reject(db, actor=user, request_id=request_id, note=body.note)
            v = await w_svc.get_view(db, request_id)
        await db.commit()
        return _out(v)
    except payouts.PayoutError as e:
        await db.commit()  # проверка сети могла закрыть заявку как выплаченную
        raise _payout_http(e) from e
    except WithdrawPermissionError as e:
        raise HTTPException(status_code=403, detail=_ru(e)) from e
    except WithdrawStateError as e:
        raise HTTPException(status_code=409, detail=_ru(e)) from e
    except WithdrawError as e:
        raise HTTPException(status_code=400, detail=_ru(e)) from e
