/**
 * Подсказка с лимитами вывода в форме игрока (Профиль → Вывод, issue #202).
 *
 * Источник — `GET /withdraw/limits`: настройки владельца (минимум, максимум за заявку, сутки на игрока)
 * и рассчитанное для игрока (остаток на сегодня, конец паузы, сброс суток в 00:00 МСК). 0 — лимит выключен.
 * Эффективный максимум за заявку = меньшее из «максимум за заявку» и «остаток на сегодня».
 * «Сегодня / завтра» считаются по московским суткам и по времени сервера (`server_now`), а не по часам телефона.
 */
import { t } from "@/i18n";

export type WithdrawLimitsData = {
  min_ton: string;
  linked_wallet_only?: boolean;
  max_per_request_ton?: string | number | null;
  daily_per_user_ton?: string | number | null;
  remaining_today_ton?: string | number | null;
  cooldown_until?: string | null;
  day_reset_at?: string | null;
  server_now?: string | null;
};

export type LimitsView = {
  /** строки компактной подсказки; пусто — лимитов нет (или старый сервер) */
  lines: string[];
  /** почему сейчас нельзя подать заявку: «Следующая заявка: …» (пауза или на сегодня ничего не осталось); null — можно.
   *  Показывается один раз, под формой у неактивной кнопки, в подсказку не дублируется */

  blocked: string | null;
  /** эффективный максимум за заявку; null — без ограничения */
  effectiveMax: number | null;
  min: number | null;
};

const MSK_OFFSET_MS = 3 * 3600_000;

/** «20», «0.5», «12.25»: без хвоста нулей, точка как в остальной форме */
export function fmtTon(n: number): string {
  return String(Math.round(n * 1e9) / 1e9);
}

function num(v: string | number | null | undefined): number | null {
  if (v == null || v === "") return null;
  const n = Number(String(v).replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

function time(v: string | null | undefined): number | null {
  if (!v) return null;
  // сервер отдаёт UTC; без зоны считаем UTC
  const s = /[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : `${v}Z`;
  const x = Date.parse(s);
  return Number.isNaN(x) ? null : x;
}

function mskDay(ms: number): number {
  return Math.floor((ms + MSK_OFFSET_MS) / 86400_000);
}

function pad(n: number) {
  return String(n).padStart(2, "0");
}

/** Момент времени по-человечески, по Москве: «сегодня в 18:40 МСК», «завтра в 00:00 МСК», «12.12 в 09:05 МСК». */
export function mskWhen(target: number, now: number): string {
  const d = new Date(target + MSK_OFFSET_MS);
  const hm = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  const diff = mskDay(target) - mskDay(now);
  if (diff <= 0) return t("wallet.whenToday", { time: hm });
  if (diff === 1) return t("wallet.whenTomorrow", { time: hm });
  return t("wallet.whenDate", { date: `${pad(d.getUTCDate())}.${pad(d.getUTCMonth() + 1)}`, time: hm });
}

export function withdrawLimitsView(data: WithdrawLimitsData | undefined, clientNow: number = Date.now()): LimitsView {
  if (!data) return { lines: [], blocked: null, effectiveMax: null, min: null };
  const min = num(data.min_ton);
  const maxReq = num(data.max_per_request_ton);
  const daily = num(data.daily_per_user_ton);
  const remainingRaw = num(data.remaining_today_ton);
  const dailyOn = daily != null && daily > 0 && remainingRaw != null;
  const remaining = dailyOn ? Math.max(remainingRaw!, 0) : null;
  const maxOn = maxReq != null && maxReq > 0;

  const caps = [maxOn ? maxReq! : null, remaining].filter((x): x is number => x != null);
  const effectiveMax = caps.length ? Math.min(...caps) : null;

  const now = time(data.server_now) ?? clientNow;
  const cd = time(data.cooldown_until);
  const cooldownActive = cd != null && cd > now;
  const reset = time(data.day_reset_at);
  const nothingLeft = remaining != null && min != null && remaining < min;

  // когда снова можно подать заявку: позже из конца паузы и сброса суток (если на сегодня ничего не осталось)
  const waits: number[] = [];
  if (cooldownActive) waits.push(cd!);
  if (nothingLeft && reset != null) waits.push(reset);
  const nextAt = waits.length ? Math.max(...waits) : null;

  const lines: string[] = [];
  const first: string[] = [];
  if (min != null) first.push(t("wallet.limitsMin", { v: fmtTon(min) }));
  // показываем эффективный максимум (меньшее из максимума за заявку и остатка на сегодня), если он ещё не ниже минимума
  const shownMax = effectiveMax ?? (maxOn ? maxReq : null);
  if (shownMax != null && !(min != null && shownMax < min)) first.push(t("wallet.limitsMax", { v: fmtTon(shownMax) }));
  if (first.length) lines.push(first.join(" · "));
  const belowMin = effectiveMax != null && min != null && effectiveMax < min;
  if (dailyOn && !belowMin) {
    lines.push(t("wallet.limitsToday", { left: fmtTon(remaining!), cap: fmtTon(daily!) }));
  } else if (dailyOn) {
    lines.push(t("wallet.limitsTodayNone", { cap: fmtTon(daily!) }));
  }

  return {
    lines,
    blocked: nextAt != null ? t("wallet.limitsNext", { when: mskWhen(nextAt, now) }) : null,
    effectiveMax,
    min,
  };
}
