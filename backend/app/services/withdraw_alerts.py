"""Оповещения владельцу о новых заявках на вывод в закрытый Telegram-чат.

Карточка только текстовая, без кнопок: выплата идёт в Кассе. Заголовок не начинается
с «Тикет #» и «Жалоба #», чтобы реплай в чате не запускал ответ по тикету.
Адрес кошелька и Telegram ID в карточку не пишем.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.user import User
from app.services import gameday
from app.services import support_topics
from app.services import withdraw_limits as limits_cfg
from app.services.economy import get_setting
from app.services.withdraw import WithdrawView

log = logging.getLogger(__name__)


def alerts_enabled(value: Any) -> bool:
    """Выключить можно только явным false; нечитаемое значение — умолчание (вкл)."""
    return limits_cfg.merged(value)["alerts_enabled"] is not False


def alert_threshold(value: Any) -> Decimal:
    """Порог «Оповещать от». 0 — обо всех заявках. Нечитаемое значение — умолчание 10 TON."""
    try:
        return limits_cfg.parse_ton(limits_cfg.merged(value)["alert_threshold_ton"], "alert_threshold_ton")
    except limits_cfg.WithdrawLimitsError:
        return Decimal(limits_cfg.DEFAULT["alert_threshold_ton"])


def should_alert(amount: Decimal, *, enabled: bool, threshold: Decimal) -> bool:
    """Слать, если оповещения включены и сумма от порога включительно. Порог 0 — все заявки."""
    if not enabled:
        return False
    if threshold == 0:
        return True
    return Decimal(amount) >= threshold


def player_label(user: User | None, *, user_id: int, username: str | None, first_name: str | None) -> str:
    """`@username` или имя и внутренний `#user_id`. Telegram ID не используем."""
    handle = ((user.username if user is not None else username) or "").strip()
    if handle:
        return f"@{handle}"
    if user is not None:
        name = " ".join(p for p in (user.first_name, user.last_name) if p).strip()
        uid = user.id
    else:
        name = (first_name or "").strip()
        uid = user_id
    if name:
        return f"{name} #{uid}"
    return f"#{uid}"


def format_msk(dt: datetime) -> str:
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    local = aware.astimezone(gameday.MSK)
    return local.strftime("%d.%m.%Y %H:%M") + " МСК"


def format_card(
    view: WithdrawView,
    user: User | None,
    *,
    review_threshold: Decimal,
) -> str:
    amount = limits_cfg.fmt(Decimal(view.amount))
    lines = [f"Вывод #{view.id} · {amount} TON"]
    if limits_cfg.needs_review(Decimal(view.amount), review_threshold):
        lines.append("Крупная · проверь вручную")
    lines.append(f"Игрок: {player_label(user, user_id=view.user_id, username=view.username, first_name=view.first_name)}")
    lines.append(f"Время: {format_msk(view.created_at)}")
    return "\n".join(lines)


async def _load_limits(db: AsyncSession) -> Any:
    try:
        return await get_setting(db, limits_cfg.KEY)
    except (KeyError, ValueError):
        return None


async def notify_new_request(db: AsyncSession, view: WithdrawView, user: User | None = None) -> None:
    """После commit создания заявки. Любая ошибка только в лог: заявка уже сохранена."""
    try:
        raw = await _load_limits(db)
        enabled = alerts_enabled(raw)
        threshold = alert_threshold(raw)
        if not should_alert(Decimal(view.amount), enabled=enabled, threshold=threshold):
            return

        chat_id = settings.support_chat_id
        if not chat_id:
            log.warning("[withdraw] SUPPORT_CHAT_ID is not set; withdraw #%s saved without alert", view.id)
            return
        if not (settings.telegram_bot_token or "").strip():
            log.warning("[withdraw] TELEGRAM_BOT_TOKEN is not set; withdraw #%s saved without alert", view.id)
            return

        if user is None:
            user = await db.get(User, view.user_id)
        text = format_card(view, user, review_threshold=limits_cfg.review_threshold(raw))
        mid = await support_topics.send_support_message("withdraws", text, db=db)
        if mid is None:
            log.warning("[withdraw] failed to send withdraw #%s alert to support chat", view.id)
    except Exception:
        log.warning("[withdraw] withdraw #%s alert failed", view.id, exc_info=True)
