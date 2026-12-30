/**
 * Новогоднее оформление: локальная дата устройства, 24 декабря — 14 января включительно.
 * Вне окна ничего не рисуем. Подмена даты — только dev/тесты (`?festive=YYYY-MM-DD` или `0`).
 */

const GREET_KEY = "nn-festive-greet";

export function isFestiveSeason(date: Date): boolean {
  const month = date.getMonth();
  const day = date.getDate();
  if (month === 11 && day >= 24) return true;
  if (month === 0 && day <= 14) return true;
  return false;
}

/** Год начала сезона: декабрь — текущий, 1–14 января — прошлый. */
export function festiveSeasonYear(date: Date): number {
  return date.getMonth() === 0 ? date.getFullYear() - 1 : date.getFullYear();
}

function overrideAllowed(): boolean {
  return import.meta.env.DEV === true;
}

/** Часы оформления. В проде всегда локальная дата устройства. */
export function festiveClock(now: Date = new Date()): Date {
  if (!overrideAllowed()) return now;
  try {
    const q = new URLSearchParams(window.location.search).get("festive");
    if (q === "0" || q === "off") return new Date(now.getFullYear(), 5, 15, 12, 0, 0);
    const m = q && /^(\d{4})-(\d{2})-(\d{2})$/.exec(q);
    if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12, 0, 0);
  } catch {
    /* */
  }
  return now;
}

export function festiveActive(now: Date = festiveClock()): boolean {
  return isFestiveSeason(now);
}

export function readFestiveGreetYear(): number {
  try {
    const n = Number(localStorage.getItem(GREET_KEY) || "0");
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  } catch {
    return 0;
  }
}

export function writeFestiveGreetYear(year: number) {
  try {
    if (year > 0) localStorage.setItem(GREET_KEY, String(Math.floor(year)));
  } catch {
    /* private mode */
  }
}

export function festiveGreetOpen(now: Date = festiveClock()): boolean {
  if (!isFestiveSeason(now)) return false;
  return readFestiveGreetYear() !== festiveSeasonYear(now);
}

export function snowMotionAllowed(): boolean {
  try {
    if (document.documentElement.classList.contains("low-end")) return false;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  } catch {
    return false;
  }
  return true;
}
