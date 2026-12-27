"""Owner/admin controls."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import role_admin
from app.services.roles import (
    can_assign_admin,
    can_assign_owner,
    can_deploy,
    is_deployer,
    is_platform_owner,
)

router = APIRouter(prefix="/admin", tags=["admin"])


class RoleBody(BaseModel):
    telegram_id: int
    is_admin: bool | None = None
    is_ambassador: bool | None = None
    is_deployer: bool | None = None
    is_owner: bool | None = None


class UserRoleOut(BaseModel):
    id: int
    telegram_id: int
    username: str | None
    is_admin: bool
    is_ambassador: bool
    is_deployer: bool = False
    can_deploy: bool = False
    is_owner: bool


def _role_out(u: User) -> UserRoleOut:
    return UserRoleOut(
        id=u.id,
        telegram_id=u.telegram_id,
        username=u.username,
        is_admin=bool(u.is_admin),
        is_ambassador=bool(u.is_ambassador),
        is_deployer=is_deployer(u),
        can_deploy=can_deploy(u),
        is_owner=is_platform_owner(u),
    )


@router.post("/roles", response_model=UserRoleOut)
async def set_roles(
    body: RoleBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        target = await role_admin.change_roles(
            db,
            user,
            body.telegram_id,
            is_admin_=body.is_admin,
            is_ambassador=body.is_ambassador,
            is_deployer_=body.is_deployer,
            is_owner=body.is_owner,
        )
    except role_admin.RoleChangeError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from e
    return _role_out(target)


class StaffRow(BaseModel):
    telegram_id: int
    username: str | None
    first_name: str | None
    from_env: bool = False
    granted_by: str | None = None
    granted_at: datetime | None = None


class StaffOut(BaseModel):
    owners: list[StaffRow]
    admins: list[StaffRow]
    can_manage_admins: bool
    can_manage_owners: bool


class UserSearchRow(BaseModel):
    telegram_id: int
    username: str | None
    first_name: str | None
    is_owner: bool
    owner_from_env: bool
    is_admin: bool
    is_deployer: bool


def require_role_manager(user: User = Depends(get_current_user)) -> User:
    """«Роли»: владельцы (админы) и деплойеры (владельцы)."""
    if not (can_assign_admin(user) or can_assign_owner(user)):
        raise HTTPException(status_code=403, detail="owner or deployer required")
    return user


@router.get("/roles/staff", response_model=StaffOut)
async def roles_staff(user: User = Depends(require_role_manager), db: AsyncSession = Depends(get_db)):
    data = await role_admin.staff(db)
    return StaffOut(
        owners=[StaffRow(**r) for r in data["owners"]],
        admins=[StaffRow(**r) for r in data["admins"]],
        can_manage_admins=can_assign_admin(user),
        can_manage_owners=can_assign_owner(user),
    )


@router.get("/users/search", response_model=list[UserSearchRow])
async def users_search(
    q: str = Query(min_length=1, max_length=64),
    user: User = Depends(require_role_manager),
    db: AsyncSession = Depends(get_db),
):
    return [UserSearchRow(**role_admin.user_roles(u)) for u in await role_admin.search_users(db, q)]


@router.get("/me/roles", response_model=UserRoleOut)
async def my_roles(user: User = Depends(get_current_user)):
    return _role_out(user)


from app.services import gameday
from sqlalchemy import func, select


@router.get("/stats")
async def owner_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")

    total = await db.scalar(select(func.count()).select_from(User))
    today_start = gameday.day_start_of()  # «сегодня» — игровой день, с 00:00 МСК
    today = await db.scalar(
        select(func.count()).select_from(User).where(User.created_at >= today_start)
    )
    return {
        "total_users": total or 0,
        "registrations_today": today or 0,
    }


class SupportStatsOut(BaseModel):
    open_count: int
    answered_count: int
    closed_count: int
    total_count: int


@router.get("/support/stats", response_model=SupportStatsOut)
async def support_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")
    from app.services import support_tickets as tickets

    return SupportStatsOut(**(await tickets.stats(db)))


def _require_owner(user: User) -> None:
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")


def _raise_ticket(err) -> None:
    detail = jsonable_encoder({"code": err.code, "message": err.message, **err.extra})
    raise HTTPException(status_code=err.status, detail=detail) from err


class OwnerTicketAuthorOut(BaseModel):
    id: int | None
    username: str | None
    display_name: str | None


class OwnerTicketOut(BaseModel):
    id: int
    status: str
    category: str
    message: str
    reply_text: str | None
    has_screenshot: bool
    created_at: datetime
    replied_at: datetime | None
    updated_at: datetime
    author: OwnerTicketAuthorOut


class OwnerTicketListOut(BaseModel):
    items: list[OwnerTicketOut]
    total: int
    limit: int
    status: str
    open_count: int
    answered_count: int
    closed_count: int
    total_count: int


class OwnerTicketReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    expected_status: str | None = None


class OwnerTicketReplyOut(BaseModel):
    ticket: OwnerTicketOut
    delivered: bool


@router.get("/support/tickets", response_model=OwnerTicketListOut)
async def owner_support_tickets(
    status: str = Query(default="open"),
    limit: int = Query(default=50, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_owner(user)
    from app.services import support_tickets as tickets

    try:
        data = await tickets.list_owner_tickets(db, status=status, limit=limit)
    except tickets.TicketError as e:
        _raise_ticket(e)
    return OwnerTicketListOut(**data)


@router.post("/support/tickets/{ticket_id}/reply", response_model=OwnerTicketReplyOut)
async def owner_support_reply(
    ticket_id: int,
    body: OwnerTicketReplyIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_owner(user)
    from app.services import support_tickets as tickets

    ticket = await tickets.get_ticket_locked(db, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    try:
        result = await tickets.owner_reply_ticket(
            db,
            ticket,
            reply_text=body.text,
            expected_status=body.expected_status,
            replied_by_tg_id=user.telegram_id,
        )
    except tickets.TicketError as e:
        await db.rollback()
        _raise_ticket(e)
    await db.commit()
    await db.refresh(ticket)
    await tickets.sync_chat_after_app(ticket, tickets.APP_REPLY_NOTE.format(id=ticket.id), db=db)
    await db.commit()
    return OwnerTicketReplyOut(
        ticket=OwnerTicketOut(**(await tickets.owner_ticket_out(db, ticket))),
        delivered=bool(result["delivered"]),
    )


@router.post("/support/tickets/{ticket_id}/close", response_model=OwnerTicketOut)
async def owner_support_close(
    ticket_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_owner(user)
    from app.services import support_tickets as tickets

    ticket = await tickets.get_ticket_locked(db, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    try:
        await tickets.owner_close_ticket(db, ticket)
    except tickets.TicketError as e:
        await db.rollback()
        _raise_ticket(e)
    await db.commit()
    await db.refresh(ticket)
    await tickets.sync_chat_after_app(ticket, tickets.APP_CLOSE_NOTE.format(id=ticket.id), db=db)
    await db.commit()
    return OwnerTicketOut(**(await tickets.owner_ticket_out(db, ticket)))



from app.services import kassa as kassa_svc


@router.get("/kassa")
async def owner_kassa(
    period: kassa_svc.Period = Query(default="7d"),
    refresh: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_platform_owner(user):
        raise HTTPException(status_code=403, detail="owner only")
    return await kassa_svc.build_summary(db, period=period, refresh=refresh)
