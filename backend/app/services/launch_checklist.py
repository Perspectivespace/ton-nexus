"""Чеклист владельца после полного сброса города.

Хранится в economy_settings.launch_checklist без новой миграции.
Ключ служебный: в кабинете «Экономика» не показывается.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.economy import EconomySetting
from app.services import city_pause as city_pause_svc
from app.services.economy import get_setting
from app.services.economy_seed import DEFAULTS
from app.services import withdraw_limits as wl

KEY = "launch_checklist"

MANUAL_ITEMS: tuple[tuple[str, str], ...] = (
    ("starter_tasks", "Проверить стартовые задания"),
    ("promos", "Проверить промокоды"),
    ("help", "Проверить /help"),
    ("unpause", "Снять город с паузы"),
)
MANUAL_IDS = frozenset(k for k, _ in MANUAL_ITEMS)

DEFAULT: dict[str, Any] = {
    "active": False,
    "reset_at": None,
    "reset_by": None,
    "manual": {k: False for k, _ in MANUAL_ITEMS},
}


class LaunchChecklistError(ValueError):
    """Неверные значения чеклиста."""


def defaults() -> dict[str, Any]:
    return {
        "active": False,
        "reset_at": None,
        "reset_by": None,
        "manual": {k: False for k, _ in MANUAL_ITEMS},
    }


def _manual(raw: Any) -> dict[str, bool]:
    src = raw if isinstance(raw, dict) else {}
    return {k: src.get(k) is True for k, _ in MANUAL_ITEMS}


def normalize(raw: Any) -> dict[str, Any]:
    out = defaults()
    if not isinstance(raw, dict):
        return out
    out["active"] = raw.get("active") is True
    reset_at = raw.get("reset_at")
    out["reset_at"] = reset_at if isinstance(reset_at, str) and reset_at else None
    reset_by = raw.get("reset_by")
    out["reset_by"] = reset_by if isinstance(reset_by, int) and not isinstance(reset_by, bool) else None
    out["manual"] = _manual(raw.get("manual"))
    return out


async def load(session: AsyncSession) -> dict[str, Any]:
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == KEY))
    if row is None:
        return defaults()
    try:
        raw = json.loads(row.value_json)
    except (TypeError, ValueError):
        return defaults()
    return normalize(raw)


async def save(session: AsyncSession, state: dict[str, Any]) -> dict[str, Any]:
    clean = normalize(state)
    payload = json.dumps(clean, ensure_ascii=False)
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == KEY))
    if row is None:
        session.add(
            EconomySetting(
                key=KEY,
                value_json=payload,
                description="Чеклист владельца перед запуском после сброса города",
            )
        )
    else:
        row.value_json = payload
    await session.flush()
    return clean


async def activate(session: AsyncSession, *, user_id: int) -> dict[str, Any]:
    return await save(
        session,
        {
            "active": True,
            "reset_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "reset_by": int(user_id),
            "manual": {k: False for k, _ in MANUAL_ITEMS},
        },
    )


async def set_manual(session: AsyncSession, patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise LaunchChecklistError("Галочки должны быть объектом")
    unknown = [k for k in patch if k not in MANUAL_IDS]
    if unknown:
        raise LaunchChecklistError("Неизвестный пункт чеклиста")
    state = await load(session)
    if not state["active"]:
        raise LaunchChecklistError("Чеклист сейчас не активен")
    manual = dict(state["manual"])
    for key, value in patch.items():
        if not isinstance(value, bool):
            raise LaunchChecklistError("Галочка должна быть да/нет")
        manual[key] = value
    state["manual"] = manual
    return await save(session, state)


async def close(session: AsyncSession) -> dict[str, Any]:
    state = await load(session)
    if not state["active"]:
        raise LaunchChecklistError("Чеклист уже скрыт")
    state["active"] = False
    return await save(session, state)


def _ok_item(item_id: str, label: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"id": item_id, "label": label, "ok": bool(ok), "detail": detail}


async def auto_checks(session: AsyncSession) -> list[dict[str, Any]]:
    """Живые проверки по текущим настройкам и состоянию сервера. Без секретов и адресов."""
    items: list[dict[str, Any]] = []

    economy_keys = ("miner_base_rate", "soft_caps", "daily_rewards", "withdraw_limits", "min_withdraw_ton")
    missing = [k for k in economy_keys if k not in DEFAULTS]
    readable = True
    try:
        for key in economy_keys:
            await get_setting(session, key)
    except Exception:
        readable = False
    items.append(
        _ok_item(
            "economy",
            "Настройки экономики",
            readable and not missing,
            "Ключевые настройки читаются" if readable else "Не удалось прочитать настройки",
        )
    )

    miner_ok = False
    miner_detail = "Ставка майнера не задана"
    try:
        rate = await get_setting(session, "miner_base_rate")
        caps = await get_setting(session, "soft_caps")
        ton = None
        if isinstance(rate, dict):
            ton = rate.get("ton_per_hour")
        miner_ok = ton is not None and str(ton) not in ("", "0", "0.0") and isinstance(caps, dict) and bool(caps)
        miner_detail = f"Ставка {ton} TON/ч" if miner_ok else "Проверьте ставку и потолки майнера"
    except Exception:
        miner_detail = "Не удалось прочитать настройки майнера"
    items.append(_ok_item("miner", "Майнер", miner_ok, miner_detail))

    daily_ok = False
    daily_detail = "Ежедневные награды не заданы"
    try:
        daily = await get_setting(session, "daily_rewards")
        days = [f"day_{i}" for i in range(1, 8)]
        daily_ok = isinstance(daily, dict) and all(d in daily for d in days)
        daily_detail = "Награды дней 1–7 заданы" if daily_ok else "Нужны награды всех семи дней"
    except Exception:
        daily_detail = "Не удалось прочитать ежедневные награды"
    items.append(_ok_item("daily", "Ежедневная награда", daily_ok, daily_detail))

    withdraw_ok = False
    withdraw_detail = "Лимиты вывода не заданы"
    try:
        limits = wl.merged(await get_setting(session, wl.KEY))
        minimum = await get_setting(session, wl.MIN_KEY)
        min_ton = minimum.get("ton") if isinstance(minimum, dict) else minimum
        withdraw_ok = bool(limits) and min_ton is not None
        withdraw_detail = f"Минимум {min_ton} TON" if withdraw_ok else "Проверьте лимиты вывода"
    except Exception:
        withdraw_detail = "Не удалось прочитать лимиты вывода"
    items.append(_ok_item("withdraw", "Лимиты выводов", withdraw_ok, withdraw_detail))

    chat_ok = settings.support_chat_id is not None
    items.append(
        _ok_item(
            "support_chat",
            "Закрытый чат поддержки",
            chat_ok,
            "Чат подключён" if chat_ok else "SUPPORT_CHAT_ID не задан",
        )
    )

    pause = await city_pause_svc.load(session)
    paused = bool(pause.get("paused"))
    items.append(
        _ok_item(
            "city_pause",
            "Пауза города",
            paused,
            "Город на паузе" if paused else "Город открыт — перед запуском лучше держать паузу",
        )
    )
    return items


async def view(session: AsyncSession, *, can_edit: bool) -> dict[str, Any]:
    state = await load(session)
    pause = await city_pause_svc.load(session)
    return {
        "active": bool(state["active"]),
        "reset_at": state["reset_at"],
        "auto": await auto_checks(session),
        "manual": [
            {"id": key, "label": label, "done": bool(state["manual"].get(key))}
            for key, label in MANUAL_ITEMS
        ],
        "city_paused": bool(pause.get("paused")),
        "can_edit": bool(can_edit),
    }
