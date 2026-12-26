"""Жалобы на задания: создание игроком, разбор владельцем и админами, внутренний API бота."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_bot
from app.db.session import get_db
from app.models.user import User
from app.services import task_reports as svc

router = APIRouter(tags=["reports"])


class ReportCreateIn(BaseModel):
    reason: str = Field(min_length=1, max_length=16)
    comment: str | None = Field(default=None, max_length=500)


class ReportCreatedOut(BaseModel):
    id: int
    task_id: int
    reason: str
    status: str
    created_at: datetime


class UserBriefOut(BaseModel):
    id: int
    telegram_id: int
    username: str | None
    first_name: str | None


class ReportItemOut(BaseModel):
    id: int
    task_id: int
    task_title: str | None
    task_status: str | None
    author: UserBriefOut | None
    reporter: UserBriefOut | None
    reason: str
    reason_label: str
    comment: str | None
    status: str
    resolution_note: str | None
    resolved_by: UserBriefOut | None
    resolved_at: datetime | None
    created_at: datetime


class ReportListOut(BaseModel):
    items: list[ReportItemOut]
    total: int
    open_count: int
    limit: int
    offset: int
    status: str


class ResolveIn(BaseModel):
    decision: str = Field(min_length=1, max_length=16)
    note: str | None = Field(default=None, max_length=500)


class BotResolveIn(ResolveIn):
    resolved_by_tg_id: int | None = None


class ResolveOut(BaseModel):
    id: int
    status: str
    resolution_note: str | None
    resolved_by_id: int | None
    resolved_at: datetime | None


def _raise(err: svc.ReportError) -> None:
    raise HTTPException(status_code=err.status, detail={"code": err.code, "message": err.message}) from err


def _require_moderator(user: User) -> None:
    if not svc.can_moderate(user):
        raise HTTPException(status_code=403, detail="owner or admin required")


@router.post("/tasks/{task_id}/reports", response_model=ReportCreatedOut, status_code=201)
async def create_report(
    task_id: int,
    body: ReportCreateIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        report = await svc.create_report(
            db, user, task_id=task_id, reason=body.reason, comment=body.comment
        )
    except svc.ReportError as e:
        await db.rollback()
        _raise(e)
    await db.commit()
    await db.refresh(report)
    return ReportCreatedOut(**svc.created_out(report))


@router.get("/admin/reports", response_model=ReportListOut)
async def admin_list_reports(
    status: str = Query(default="open"),
    limit: int = Query(default=svc.LIST_DEFAULT, ge=1, le=svc.LIST_MAX),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_moderator(user)
    try:
        data = await svc.list_reports(db, status=status, limit=limit, offset=offset)
    except svc.ReportError as e:
        _raise(e)
    return ReportListOut(**data)


@router.post("/admin/reports/{report_id}/resolve", response_model=ResolveOut)
async def admin_resolve_report(
    report_id: int,
    body: ResolveIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_moderator(user)
    report = await svc.get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="report not found")
    try:
        await svc.resolve_report(db, report, actor=user, decision=body.decision, note=body.note)
    except svc.ReportError as e:
        await db.rollback()
        _raise(e)
    await db.commit()
    await db.refresh(report)
    return ResolveOut(**svc.resolve_out(report))


@router.post("/support/internal/reports/{report_id}/resolve", response_model=ResolveOut)
async def internal_resolve_report(
    report_id: int,
    body: BotResolveIn,
    db: AsyncSession = Depends(get_db),
    __: None = Depends(require_bot),
):
    report = await svc.get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="report not found")
    try:
        await svc.resolve_from_bot(
            db,
            report,
            decision=body.decision,
            note=body.note,
            resolved_by_tg_id=body.resolved_by_tg_id,
        )
    except svc.ReportError as e:
        await db.rollback()
        _raise(e)
    await db.commit()
    await db.refresh(report)
    return ResolveOut(**svc.resolve_out(report))
