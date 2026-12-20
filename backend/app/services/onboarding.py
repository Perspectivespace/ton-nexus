"""Знакомство игрока: вводные экраны при первом входе и разовые подсказки в разделах.

Состояние хранится у игрока на сервере (users.onboarding), чтобы не повторяться на другом устройстве.
Повторить знакомство можно из Профиля → «Настройки» (сброс).
Экскурсия гида владельца хранится там же ключом owner_tour: сброс знакомства игрока её не стирает.
"""

from __future__ import annotations

from typing import Any

from app.models.user import User

# разделы дока: Главная, Майнер, Заработок, Профиль
HINTS = ("home", "miner", "earn", "profile")


def _raw(user: User) -> dict[str, Any]:
    return user.onboarding if isinstance(user.onboarding, dict) else {}


def state(user: User) -> dict[str, Any]:
    raw = _raw(user)
    hints = [h for h in HINTS if h in (raw.get("hints") or [])]
    return {
        "intro_done": bool(raw.get("intro")),
        "hints": hints,
        "owner_tour_done": bool(raw.get("owner_tour")),
    }


def apply(
    user: User,
    *,
    intro_done: bool | None = None,
    hint: str | None = None,
    reset: bool = False,
    owner_tour_done: bool | None = None,
) -> dict[str, Any]:
    """Отметить показанное. reset — начать знакомство заново (вводные экраны и все подсказки).

    owner_tour при reset сохраняется: экскурсия гида к знакомству игрока не относится.
    """
    if hint is not None and hint not in HINTS:
        raise ValueError("unknown hint")
    prev = state(user)
    # текущее значение owner_tour всегда переносим: и обычная запись, и reset его не затирают
    cur: dict[str, Any] = (
        {"intro": False, "hints": [], "owner_tour": prev["owner_tour_done"]}
        if reset
        else {"intro": prev["intro_done"], "hints": list(prev["hints"]), "owner_tour": prev["owner_tour_done"]}
    )
    if intro_done is not None:
        cur["intro"] = bool(intro_done)
    if hint is not None and hint not in cur["hints"]:
        cur["hints"] = [h for h in HINTS if h in cur["hints"] or h == hint]
    if owner_tour_done is not None:
        cur["owner_tour"] = bool(owner_tour_done)
    user.onboarding = cur  # новый объект — SQLAlchemy видит изменение JSON
    return state(user)
