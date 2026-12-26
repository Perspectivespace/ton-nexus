"""Лимиты вывода — настройка `withdraw_limits`: значения по умолчанию, проверка, чтение для применения.

Сейчас действуют три лимита на игрока (`withdraw.create_request`): максимум за заявку, сумма за сутки
по Москве и пауза между заявками — и «только на привязанный кошелёк». Порог ручной проверки применяется
в Кассе: открытая заявка от порога получает метку «Крупная · проверь вручную» (`withdraw.list_pending`).
Оповещения владельцу (`alerts_enabled`, `alert_threshold_ton`) уходят в закрытый чат после создания заявки.
Остальные поля (общий потолок — не нужен, режим) пока только хранятся.
Минимум живёт в своей старой настройке `min_withdraw_ton`, здесь — перекрёстная проверка с ним.

Суммы хранятся строками TON («50», «0.5»), 0 = выключено. Без зависимостей от БД
(импортируется из economy_seed и economy_admin).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

KEY = "withdraw_limits"
MIN_KEY = "min_withdraw_ton"

MODES = ("manual", "auto")
GLOBAL_CAP_ACTIONS = ("refuse", "hold")

MAX_TON = Decimal("1000000")
MAX_COOLDOWN_HOURS = 720  # 30 суток
NANO_DIGITS = 9

# суммы TON: 0 — «выключено»
TON_FIELDS = (
    "review_threshold_ton",
    "max_per_request_ton",
    "daily_per_user_ton",
    "global_daily_ton",
    "alert_threshold_ton",
)
# из них «потолки»: если включены, должны быть не меньше минимума заявки (иначе вывод невозможен)
CAP_FIELDS = ("max_per_request_ton", "daily_per_user_ton", "global_daily_ton")

LABELS_RU: dict[str, str] = {
    "mode": "Режим",
    "review_threshold_ton": "Всегда вручную от",
    "max_per_request_ton": "Максимум за заявку",
    "daily_per_user_ton": "В сутки на игрока",
    "global_daily_ton": "Общий потолок в сутки",
    "global_cap_action": "Когда общий потолок исчерпан",
    "cooldown_hours": "Пауза между заявками",
    "linked_wallet_only": "Только на привязанный кошелёк",
    "alerts_enabled": "Оповещения владельцу",
    "alert_threshold_ton": "Оповещать от",
}

DEFAULT: dict[str, Any] = {
    "mode": "manual",
    "review_threshold_ton": "10",
    "max_per_request_ton": "50",
    "daily_per_user_ton": "20",
    "global_daily_ton": "0",
    "global_cap_action": "refuse",
    "cooldown_hours": 24,
    "linked_wallet_only": True,
    "alerts_enabled": True,
    "alert_threshold_ton": "10",
}


class WithdrawLimitsError(ValueError):
    pass


def merged(value: Any) -> dict[str, Any]:
    """Сохранённое значение поверх умолчаний: в старой записи нет новых полей — подставляем умолчания."""
    out = dict(DEFAULT)
    if isinstance(value, dict):
        out.update({k: v for k, v in value.items() if k in DEFAULT})
    return out


def parse_ton(value: Any, label: str, *, allow_zero: bool = True) -> Decimal:
    """Сумма TON: число или строка, конечное, не отрицательное, не больше потолка, до 9 знаков после точки."""
    if isinstance(value, bool) or value is None or value == "":
        raise WithdrawLimitsError(f"{label}: нужно число (0 — выключено)" if allow_zero else f"{label}: нужно число")
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as e:
        raise WithdrawLimitsError(f"{label}: нужно число") from e
    if not d.is_finite():
        raise WithdrawLimitsError(f"{label}: нужно конечное число")
    if d < 0:
        raise WithdrawLimitsError(f"{label}: не меньше 0")
    if d == 0 and not allow_zero:
        raise WithdrawLimitsError(f"{label}: должно быть больше 0")
    if d > MAX_TON:
        raise WithdrawLimitsError(f"{label}: не больше {MAX_TON:f}")
    if -d.as_tuple().exponent > NANO_DIGITS:
        raise WithdrawLimitsError(f"{label}: не больше {NANO_DIGITS} знаков после точки")
    return d


def fmt(d: Decimal) -> str:
    """«50», «0.5»: без хвоста нулей и без экспоненты."""
    return "0" if d == 0 else format(d.normalize(), "f")


def check_min(min_ton: Decimal, limits: dict[str, Any]) -> None:
    """Включённые потолки не могут быть меньше минимума заявки: иначе вывести нельзя вообще."""
    for f in CAP_FIELDS:
        cap = Decimal(str(limits[f]))
        if cap > 0 and cap < min_ton:
            raise WithdrawLimitsError(
                f"«{LABELS_RU[f]}» ({fmt(cap)} TON) меньше минимума вывода ({fmt(min_ton)} TON) — вывод стал бы невозможен"
            )


def normalize(value: Any, *, min_ton: Decimal | None = None) -> dict[str, Any]:
    """Проверка и приведение к одной форме. Недостающие поля берутся из умолчаний, лишние — ошибка."""
    if not isinstance(value, dict):
        raise WithdrawLimitsError("Лимиты вывода должны быть объектом")
    extra = sorted(set(value) - set(DEFAULT))
    if extra:
        raise WithdrawLimitsError(f"лишние поля: {', '.join(extra)}")
    v = merged(value)
    out: dict[str, Any] = {}

    if v["mode"] not in MODES:
        raise WithdrawLimitsError(f"{LABELS_RU['mode']}: manual или auto")
    out["mode"] = v["mode"]

    for f in TON_FIELDS:
        out[f] = fmt(parse_ton(v[f], LABELS_RU[f]))

    if v["global_cap_action"] not in GLOBAL_CAP_ACTIONS:
        raise WithdrawLimitsError(f"{LABELS_RU['global_cap_action']}: refuse или hold")
    out["global_cap_action"] = v["global_cap_action"]

    ch = v["cooldown_hours"]
    if isinstance(ch, bool) or not isinstance(ch, (int, str)) or not str(ch).strip().lstrip("-").isdigit():
        raise WithdrawLimitsError(f"{LABELS_RU['cooldown_hours']}: целое число часов (0 — выключено)")
    ch = int(str(ch).strip())
    if not 0 <= ch <= MAX_COOLDOWN_HOURS:
        raise WithdrawLimitsError(f"{LABELS_RU['cooldown_hours']}: от 0 до {MAX_COOLDOWN_HOURS} часов")
    out["cooldown_hours"] = ch

    for f in ("linked_wallet_only", "alerts_enabled"):
        if not isinstance(v[f], bool):
            raise WithdrawLimitsError(f"{LABELS_RU[f]}: вкл или выкл")
        out[f] = v[f]

    if min_ton is not None:
        check_min(min_ton, out)
    return {k: out[k] for k in DEFAULT}  # порядок как в умолчаниях: по нему поля идут в кабинете


def normalize_min(value: Any, limits: dict[str, Any] | None = None) -> dict[str, Any]:
    """`min_withdraw_ton` = {"ton": "0.2"}: конечное число больше 0. Проверка только при сохранении:
    уже записанные значения не трогаем. Если заданы потолки, минимум не может быть выше них."""
    if not isinstance(value, dict):
        raise WithdrawLimitsError("Минимальный вывод должен быть объектом")
    if "ton" not in value:
        raise WithdrawLimitsError("Минимальный вывод: нет поля ton")
    d = parse_ton(value["ton"], "Минимальный вывод", allow_zero=False)
    if limits is not None:
        check_min(d, merged(limits))
    return {**value, "ton": fmt(d)}


@dataclass(frozen=True)
class UserLimits:
    """Лимиты на игрока в том виде, в каком их применяет `create_request`. 0 — выключено."""

    max_per_request: Decimal
    daily_per_user: Decimal
    cooldown_hours: int
    linked_wallet_only: bool = True


def user_limits(value: Any) -> UserLimits:
    """Читает сохранённую настройку для применения. Значение проверено при сохранении, но запись в базе
    могли поправить руками: нечитаемое поле берём из умолчаний, а не роняем вывод."""
    v = merged(value)

    def ton(field: str) -> Decimal:
        try:
            return parse_ton(v[field], field)
        except WithdrawLimitsError:
            return Decimal(DEFAULT[field])

    try:
        hours = int(str(v["cooldown_hours"]).strip())
        if isinstance(v["cooldown_hours"], bool) or not 0 <= hours <= MAX_COOLDOWN_HOURS:
            raise ValueError
    except ValueError:
        hours = DEFAULT["cooldown_hours"]
    # выключить можно только явным false; нечитаемое значение — безопасное умолчание (вкл)
    linked_only = v["linked_wallet_only"] is not False
    return UserLimits(ton("max_per_request_ton"), ton("daily_per_user_ton"), hours, linked_only)


def review_threshold(value: Any) -> Decimal:
    """Порог ручной проверки для Кассы (`review_threshold_ton`). 0 — метка выключена.
    Нечитаемое значение в базе — умолчание (10 TON): лучше лишняя метка, чем пропущенная крупная заявка."""
    try:
        return parse_ton(merged(value)["review_threshold_ton"], "review_threshold_ton")
    except WithdrawLimitsError:
        return Decimal(DEFAULT["review_threshold_ton"])


def needs_review(amount: Decimal, threshold: Decimal) -> bool:
    """Заявка от порога включительно. Порог 0 — метка выключена."""
    return threshold > 0 and Decimal(amount) >= threshold
