"""Жалобы на задания: приём, антиспам, карточка в закрытый чат, разбор владельцем и админами."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.task import Task
from app.models.task_report import REASONS, STATUSES, TaskReport
from app.models.user import User
from app.services import gameday
from app.services import support_topics
from app.services import tg_notify
from app.services.roles import is_admin, is_platform_owner

log = logging.getLogger(__name__)

MAX_COMMENT = 500
MAX_NOTE = 500
RATE_INTERVAL = timedelta(minutes=1)
DAILY_LIMIT = 5
LIST_DEFAULT = 20
LIST_MAX = 50

REASON_LABELS = {
    "spam": "Спам или реклама",
    "scam": "Обман или мошенничество",
    "mismatch": "Не соответствует описанию / невыполнимо",
    "unsafe": "Опасные действия или сбор личных данных",
    "prohibited": "Запрещённый или оскорбительный контент",
    "other": "Другое",
}

STATUS_LABELS = {
    "open": "открыта",
    "accepted": "принята",
    "rejected": "отклонена",
}

DECISIONS = ("accepted", "rejected")


class ReportError(ValueError):
    def __init__(self, message: str, status: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def can_moderate(user: User) -> bool:
    return is_platform_owner(user) or bool(getattr(user, "is_admin", False))


def normalize_reason(raw: str | None) -> str:
    reason = (raw or "").strip().lower()
    if reason not in REASONS:
        raise ReportError("Неизвестная причина жалобы", 400, "bad_reason")
    return reason


def normalize_comment(raw: str | None, *, reason: str) -> str | None:
    text = (raw or "").strip()
    if reason == "other" and not text:
        raise ReportError("Для причины «Другое» нужен комментарий", 400, "comment_required")
    if len(text) > MAX_COMMENT:
        raise ReportError("Комментарий: не длиннее 500 символов", 400, "bad_comment")
    return text or None


def normalize_note(raw: str | None) -> str | None:
    text = (raw or "").strip()
    if len(text) > MAX_NOTE:
        raise ReportError("Заметка: не длиннее 500 символов", 400, "bad_note")
    return text or None


def normalize_decision(raw: str | None) -> str:
    decision = (raw or "").strip().lower()
    if decision not in DECISIONS:
        raise ReportError("Решение: accepted или rejected", 400, "bad_decision")
    return decision


def normalize_status_filter(raw: str | None) -> str:
    status = (raw or "open").strip().lower()
    if status not in (*STATUSES, "all"):
        raise ReportError("Статус: open, accepted, rejected или all", 400, "bad_status")
    return status


def _who(user: User | None) -> str:
    if user is None:
        return "—"
    name = " ".join(p for p in (user.first_name, user.last_name) if p).strip()
    handle = f"@{user.username}" if user.username else ""
    return " ".join(p for p in (handle, f"({name})" if name else "") if p) or f"id {user.id}"


def report_keyboard(report_id: int) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "Принято", "callback_data": f"report:accept:{report_id}"},
                {"text": "Отклонить", "callback_data": f"report:reject:{report_id}"},
            ]
        ]
    }


def format_card(
    report: TaskReport,
    task: Task,
    author: User | None,
    reporter: User,
) -> str:
    label = REASON_LABELS.get(report.reason, report.reason)
    lines = [
        f"Жалоба #{report.id} · {label}",
        "",
        f"Задание: #{task.id} «{task.title}»",
        f"Автор: {_who(author)}",
        f"Причина: {label}",
    ]
    if report.comment:
        lines.append(f"Комментарий: {report.comment}")
    lines.extend(
        [
            f"Пожаловался: {_who(reporter)}",
            f"tg_id: {reporter.telegram_id}",
        ]
    )
    if report.status != "open":
        lines.append("")
        lines.append(f"Итог: {STATUS_LABELS.get(report.status, report.status)}")
        if report.resolution_note:
            lines.append(f"Заметка: {report.resolution_note}")
    return "\n".join(lines)


async def _check_rate_limit(db: AsyncSession, reporter_id: int) -> None:
    now = utcnow()
    last = await db.scalar(
        select(func.max(TaskReport.created_at)).where(TaskReport.reporter_id == reporter_id)
    )
    if last is not None:
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if now - last < RATE_INTERVAL:
            raise ReportError("Подождите минуту перед новой жалобой", 429, "too_soon")
    day_start = gameday.day_start_of(now)
    recent = await db.scalar(
        select(func.count())
        .select_from(TaskReport)
        .where(TaskReport.reporter_id == reporter_id, TaskReport.created_at >= day_start)
    )
    if (recent or 0) >= DAILY_LIMIT:
        raise ReportError("Слишком много жалоб за сутки — попробуйте завтра", 429, "daily_limit")


async def forward_to_chat(
    report: TaskReport,
    task: Task,
    author: User | None,
    reporter: User,
    db: AsyncSession | None = None,
) -> tuple[int | None, int | None]:
    """Карточка в закрытый чат. Без настроек или при ошибке — (None, None), жалоба уже в БД."""
    chat_id = settings.support_chat_id
    if not chat_id:
        log.warning("[reports] SUPPORT_CHAT_ID is not set; report #%s saved without forwarding", report.id)
        return None, None
    if not (settings.telegram_bot_token or "").strip():
        log.warning("[reports] TELEGRAM_BOT_TOKEN is not set; report #%s saved without forwarding", report.id)
        return None, None

    card = format_card(report, task, author, reporter)
    mid = await support_topics.send_support_message(
        "reports",
        card,
        reply_markup=report_keyboard(report.id),
        db=db,
    )
    if mid is None:
        log.warning("[reports] failed to forward report #%s to support chat", report.id)
        return None, None
    return int(chat_id), mid


async def update_chat_card(
    report: TaskReport,
    task: Task | None,
    author: User | None,
    reporter: User | None,
) -> None:
    if not report.chat_id or not report.chat_message_id:
        return
    if not (settings.telegram_bot_token or "").strip():
        return
    empty = {"inline_keyboard": []}
    if task is not None and reporter is not None:
        text = format_card(report, task, author, reporter)
        edited = await tg_notify.edit_message_text(
            int(report.chat_id),
            int(report.chat_message_id),
            text,
            reply_markup=empty,
        )
        if edited:
            return
    cleared = await tg_notify.edit_reply_markup(
        int(report.chat_id),
        int(report.chat_message_id),
        reply_markup=empty,
    )
    if not cleared:
        log.warning("[reports] failed to update chat card for report #%s", report.id)


async def create_report(
    db: AsyncSession,
    user: User,
    *,
    task_id: int,
    reason: str,
    comment: str | None = None,
) -> TaskReport:
    reason_n = normalize_reason(reason)
    comment_n = normalize_comment(comment, reason=reason_n)

    task = await db.get(Task, task_id)
    if task is None:
        raise ReportError("Задание не найдено", 404, "task_not_found")
    if task.creator_id == user.id:
        raise ReportError("Нельзя пожаловаться на своё задание", 400, "own_task")

    existing = await db.scalar(
        select(TaskReport.id).where(TaskReport.task_id == task.id, TaskReport.reporter_id == user.id)
    )
    if existing is not None:
        raise ReportError("Вы уже жаловались на это задание", 409, "duplicate")

    await _check_rate_limit(db, user.id)

    report = TaskReport(
        task_id=task.id,
        reporter_id=user.id,
        reason=reason_n,
        comment=comment_n,
        status="open",
        created_at=utcnow(),
    )
    db.add(report)
    try:
        await db.flush()
    except IntegrityError as e:
        raise ReportError("Вы уже жаловались на это задание", 409, "duplicate") from e

    author = await db.get(User, task.creator_id)
    chat_id, message_id = await forward_to_chat(report, task, author, user, db=db)
    report.chat_id = chat_id
    report.chat_message_id = message_id
    await db.flush()
    return report


async def get_report(db: AsyncSession, report_id: int) -> TaskReport | None:
    return await db.get(TaskReport, report_id)


async def open_count(db: AsyncSession) -> int:
    n = await db.scalar(select(func.count()).select_from(TaskReport).where(TaskReport.status == "open"))
    return int(n or 0)


def _user_brief(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
    }


async def list_reports(
    db: AsyncSession,
    *,
    status: str = "open",
    limit: int = LIST_DEFAULT,
    offset: int = 0,
) -> dict[str, Any]:
    status_n = normalize_status_filter(status)
    lim = max(1, min(int(limit), LIST_MAX))
    off = max(0, int(offset))

    filters = []
    if status_n != "all":
        filters.append(TaskReport.status == status_n)

    count_q = select(func.count()).select_from(TaskReport)
    list_q = select(TaskReport).order_by(TaskReport.created_at.desc(), TaskReport.id.desc())
    if filters:
        count_q = count_q.where(*filters)
        list_q = list_q.where(*filters)

    total = int(await db.scalar(count_q) or 0)
    rows = list((await db.scalars(list_q.offset(off).limit(lim))).all())

    task_ids = {r.task_id for r in rows}
    user_ids = {r.reporter_id for r in rows} | {r.resolved_by_id for r in rows if r.resolved_by_id}
    tasks: dict[int, Task] = {}
    if task_ids:
        for t in (await db.scalars(select(Task).where(Task.id.in_(task_ids)))).all():
            tasks[t.id] = t
            user_ids.add(t.creator_id)
    users: dict[int, User] = {}
    if user_ids:
        for u in (await db.scalars(select(User).where(User.id.in_(user_ids)))).all():
            users[u.id] = u

    items = []
    for r in rows:
        task = tasks.get(r.task_id)
        items.append(
            {
                "id": r.id,
                "task_id": r.task_id,
                "task_title": task.title if task else None,
                "task_status": task.status if task else None,
                "author": _user_brief(users.get(task.creator_id) if task else None),
                "reporter": _user_brief(users.get(r.reporter_id)),
                "reason": r.reason,
                "reason_label": REASON_LABELS.get(r.reason, r.reason),
                "comment": r.comment,
                "status": r.status,
                "resolution_note": r.resolution_note,
                "resolved_by": _user_brief(users.get(r.resolved_by_id) if r.resolved_by_id else None),
                "resolved_at": r.resolved_at,
                "created_at": r.created_at,
            }
        )
    return {
        "items": items,
        "total": total,
        "open_count": await open_count(db),
        "limit": lim,
        "offset": off,
        "status": status_n,
    }


async def resolve_report(
    db: AsyncSession,
    report: TaskReport,
    *,
    actor: User,
    decision: str,
    note: str | None = None,
) -> TaskReport:
    if not can_moderate(actor):
        raise ReportError("Разбирать жалобы могут только владелец и админы", 403, "forbidden")
    decision_n = normalize_decision(decision)
    note_n = normalize_note(note)
    if report.status != "open":
        raise ReportError("Жалоба уже разобрана", 409, "already_resolved")

    now = utcnow()
    report.status = decision_n
    report.resolution_note = note_n
    report.resolved_by_id = actor.id
    report.resolved_at = now
    await db.flush()

    task = await db.get(Task, report.task_id)
    author = await db.get(User, task.creator_id) if task else None
    reporter = await db.get(User, report.reporter_id)
    await update_chat_card(report, task, author, reporter)
    return report


async def resolve_from_bot(
    db: AsyncSession,
    report: TaskReport,
    *,
    decision: str,
    note: str | None = None,
    resolved_by_tg_id: int | None = None,
) -> TaskReport:
    if resolved_by_tg_id is None:
        raise ReportError("Нужен resolved_by_tg_id", 400, "bad_actor")
    actor = await db.scalar(select(User).where(User.telegram_id == int(resolved_by_tg_id)))
    if actor is None or not can_moderate(actor):
        raise ReportError("Разбирать жалобы могут только владелец и админы", 403, "forbidden")
    return await resolve_report(db, report, actor=actor, decision=decision, note=note)


def created_out(report: TaskReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "task_id": report.task_id,
        "reason": report.reason,
        "status": report.status,
        "created_at": report.created_at,
    }


def resolve_out(report: TaskReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "status": report.status,
        "resolution_note": report.resolution_note,
        "resolved_by_id": report.resolved_by_id,
        "resolved_at": report.resolved_at,
    }


assert REASONS == ("spam", "scam", "mismatch", "unsafe", "prohibited", "other")
assert STATUSES == ("open", "accepted", "rejected")
# is_admin импортирован, чтобы права совпадали с остальным кодом: владелец тоже админ
assert callable(is_admin)
