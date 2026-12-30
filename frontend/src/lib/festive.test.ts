// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  festiveActive,
  festiveClock,
  festiveGreetOpen,
  festiveSeasonYear,
  isFestiveSeason,
  readFestiveGreetYear,
  snowMotionAllowed,
  writeFestiveGreetYear,
} from "./festive";

const at = (y: number, m: number, d: number) => new Date(y, m - 1, d, 12, 0, 0);

describe("isFestiveSeason", () => {
  it("23.12 выключено, 24.12 включено", () => {
    expect(isFestiveSeason(at(2026, 12, 23))).toBe(false);
    expect(isFestiveSeason(at(2026, 12, 24))).toBe(true);
  });

  it("14.01 включено, 15.01 выключено", () => {
    expect(isFestiveSeason(at(2027, 1, 14))).toBe(true);
    expect(isFestiveSeason(at(2027, 1, 15))).toBe(false);
  });

  it("окно любого года, края суток по локальной дате", () => {
    expect(isFestiveSeason(at(2024, 12, 31))).toBe(true);
    expect(isFestiveSeason(at(2025, 1, 1))).toBe(true);
    expect(isFestiveSeason(at(2025, 6, 1))).toBe(false);
    expect(isFestiveSeason(new Date(2026, 11, 24, 0, 0, 0))).toBe(true);
    expect(isFestiveSeason(new Date(2026, 11, 23, 23, 59, 59))).toBe(false);
  });
});

describe("festiveSeasonYear", () => {
  it("декабрь — текущий год, январь — прошлый", () => {
    expect(festiveSeasonYear(at(2026, 12, 30))).toBe(2026);
    expect(festiveSeasonYear(at(2027, 1, 10))).toBe(2026);
  });
});

describe("festive greet storage", () => {
  beforeEach(() => localStorage.clear());

  it("после закрытия плашка скрыта до следующего сезона", () => {
    const now = at(2026, 12, 30);
    expect(festiveGreetOpen(now)).toBe(true);
    writeFestiveGreetYear(festiveSeasonYear(now));
    expect(readFestiveGreetYear()).toBe(2026);
    expect(festiveGreetOpen(now)).toBe(false);
    expect(festiveGreetOpen(at(2027, 1, 5))).toBe(false);
    expect(festiveGreetOpen(at(2027, 12, 24))).toBe(true);
  });

  it("вне сезона плашка не открывается", () => {
    expect(festiveGreetOpen(at(2026, 12, 23))).toBe(false);
    expect(festiveGreetOpen(at(2027, 1, 15))).toBe(false);
  });
});

describe("snowMotionAllowed", () => {
  const originalMq = window.matchMedia;
  afterEach(() => {
    document.documentElement.classList.remove("low-end");
    window.matchMedia = originalMq;
  });

  it("на low-end снега нет", () => {
    document.documentElement.classList.add("low-end");
    expect(snowMotionAllowed()).toBe(false);
  });

  it("при prefers-reduced-motion снега нет", () => {
    window.matchMedia = ((q: string) =>
      ({
        matches: q.includes("prefers-reduced-motion"),
        media: q,
        addEventListener() {},
        removeEventListener() {},
        addListener() {},
        removeListener() {},
        dispatchEvent() {
          return false;
        },
        onchange: null,
      })) as typeof window.matchMedia;
    expect(snowMotionAllowed()).toBe(false);
  });
});

describe("festiveClock override", () => {
  const original = window.location.href;

  afterEach(() => {
    window.history.replaceState({}, "", original);
  });

  it("в dev ?festive=YYYY-MM-DD подменяет дату, ?festive=0 выключает сезон", () => {
    window.history.replaceState({}, "", "/?festive=2026-12-30");
    expect(isFestiveSeason(festiveClock(at(2026, 6, 1)))).toBe(true);
    expect(festiveActive(festiveClock(at(2026, 6, 1)))).toBe(true);
    window.history.replaceState({}, "", "/?festive=0");
    expect(festiveActive(festiveClock(at(2026, 12, 30)))).toBe(false);
  });
});
