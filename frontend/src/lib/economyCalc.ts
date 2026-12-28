/**
 * Калькулятор экономики владельца: чистые формулы песочницы.
 * Ничего не пишет в базу. Месяц в модели — 30 дней.
 */

import type { GuideFacts } from "@/lib/ownerGuide";

export const DAYS_PER_MONTH = 30;
/** Комната a4: банк = ставка × 4 места. Комиссия Арены берётся с банка. */
export const ARENA_SEATS = 4;
export const RATIO_TARGET_PCT = 110;

export type CalcScenario = {
  activePlayers: number;
  minerSharePct: number;
  minerHoursPerDay: number;
  upgradesPerPlayerMonth: number;
  tasksPerDay: number;
  avgTaskBudgetTon: number;
  adSlotsPerMonth: number;
  arenaFightsPerDay: number;
  avgArenaStakeTon: number;
  referralsPerMonth: number;
  checkinSharePct: number;
};

export type CalcEconomy = {
  minerRateTonPerHour: number;
  upgradePriceTon: number;
  upgradeChancePct: number;
  dailyCycleTon: number;
  referralRewardTon: number;
  taskCommissionPct: number;
  arenaCommissionPct: number;
  avgAdSlotTon: number;
  otherPayoutsTonMonth: number;
};

export type IncomeBreak = { tasks: number; ads: number; arena: number; upgrades: number; total: number };
export type PayoutBreak = { miner: number; daily: number; referrals: number; other: number; total: number };

export type RatioStatus = "ok" | "edge" | "loss" | "idle";

export type CalcPeriod = {
  days: number;
  income: IncomeBreak;
  payouts: PayoutBreak;
  net: number;
  /** доход / выплаты × 100; null, если выплат нет */
  ratioPct: number | null;
  status: RatioStatus;
};

/** Стартовый сценарий трафика: допущения владельца, не настройки игры. */
export const DEFAULT_SCENARIO: CalcScenario = {
  activePlayers: 100,
  minerSharePct: 70,
  minerHoursPerDay: 8,
  upgradesPerPlayerMonth: 4,
  tasksPerDay: 20,
  avgTaskBudgetTon: 0.05,
  adSlotsPerMonth: 12,
  arenaFightsPerDay: 8,
  avgArenaStakeTon: 0.1,
  referralsPerMonth: 10,
  checkinSharePct: 40,
};

export function finiteNonNeg(n: unknown): number {
  const v = typeof n === "number" ? n : Number(n);
  return Number.isFinite(v) && v > 0 ? v : 0;
}

export function clampPct(n: unknown): number {
  const v = typeof n === "number" ? n : Number(n);
  if (!Number.isFinite(v) || v <= 0) return 0;
  return v > 100 ? 100 : v;
}

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function asNum(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v.trim().replace(",", "."));
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function dayTon(row: unknown): number | null {
  const rec = asRecord(row);
  return asNum(rec?.ton ?? row);
}

function dailyCycleFromFacts(facts: GuideFacts): number | null {
  const top = asRecord(facts.daily) ?? {};
  const stored = asRecord(asRecord(facts.settings)?.daily_rewards) ?? {};
  let sum = 0;
  for (let d = 1; d <= 7; d++) {
    const key = `day_${d}`;
    const ton = dayTon(top[key]) ?? dayTon(stored[key]);
    if (ton == null) return null;
    sum += ton;
  }
  return sum;
}

function priceValues(rows: Record<string, unknown> | null): number[] {
  if (!rows) return [];
  const vals: number[] = [];
  for (const row of Object.values(rows)) {
    const rec = asRecord(row);
    const n = asNum(rec?.price_day ?? rec?.price_ton ?? row);
    if (n != null && n >= 0) vals.push(n);
  }
  return vals;
}

function avgOf(vals: number[]): number | null {
  if (!vals.length) return null;
  return vals.reduce((a, b) => a + b, 0) / vals.length;
}

/** Средняя цена слота: сначала city_ads.prices, иначе spots.*.price_day (старая тестовая БД). */
export function avgAdSlot(settings: Record<string, unknown> | undefined): number | null {
  const ads = asRecord(settings?.city_ads);
  if (!ads) return null;
  return avgOf(priceValues(asRecord(ads.prices))) ?? avgOf(priceValues(asRecord(ads.spots)));
}

function taskCommissionPct(settings: Record<string, unknown> | undefined): number | null {
  const tariff = asRecord(settings?.task_tariff);
  const visit = asRecord(tariff?.visit);
  const bp = asNum(visit?.commission_bp);
  if (bp != null) return bp / 100;
  const legacy = asRecord(settings?.task_platform_commission_bp);
  const legacyBp = asNum(legacy?.bp);
  return legacyBp != null ? legacyBp / 100 : null;
}

export const GUIDE_FIELD_LABELS = {
  minerRateTonPerHour: "Базовая ставка майнера",
  upgradePriceTon: "Средняя цена усиления",
  upgradeChancePct: "Средний шанс усиления",
  dailyCycleTon: "Сумма ежедневного круга",
  referralRewardTon: "Реферальная награда",
  taskCommissionPct: "Комиссия заданий",
  arenaCommissionPct: "Комиссия Арены",
  avgAdSlotTon: "Средняя цена рекламного слота",
} as const;

export type GuideEconomyLoad = {
  economy: CalcEconomy;
  missing: string[];
};

function takeNum(value: number | null, label: string, missing: string[], scale: (n: number) => number): number {
  if (value == null) {
    missing.push(label);
    return 0;
  }
  return scale(value);
}

/**
 * Живые параметры экономики из `GET /api/v1/owner-guide`.
 * Успешный ответ всегда даёт объект: найденные поля как есть, недостающие — 0 и в `missing`.
 * `null` только если ответа нет.
 */
export function economyFromGuide(facts: GuideFacts | null | undefined): GuideEconomyLoad | null {
  if (!facts) return null;
  const settings = facts.settings;
  const missing: string[] = [];
  const minerRate = asNum(facts.miner?.ton_per_hour) ?? asNum(asRecord(settings?.miner_base_rate)?.ton_per_hour);
  const upgradeCost = settings?.upgrade_base_cost;
  const upgradePrice = asNum(asRecord(upgradeCost)?.ton) ?? asNum(upgradeCost);
  const chanceRaw = settings?.upgrade_success_base_bp;
  const chanceBp = asNum(asRecord(chanceRaw)?.base) ?? asNum(chanceRaw);
  const dailyCycle = dailyCycleFromFacts(facts);
  const referralRaw = settings?.referral_reward;
  const referral = asNum(asRecord(referralRaw)?.ton) ?? asNum(referralRaw);
  const taskPct = taskCommissionPct(settings);
  const arenaRaw = settings?.arena;
  const arenaBp = asNum(asRecord(arenaRaw)?.commission_bp) ?? asNum(arenaRaw);
  const adSlot = avgAdSlot(settings);
  return {
    economy: {
      minerRateTonPerHour: takeNum(minerRate, GUIDE_FIELD_LABELS.minerRateTonPerHour, missing, (n) => Math.max(0, n)),
      upgradePriceTon: takeNum(upgradePrice, GUIDE_FIELD_LABELS.upgradePriceTon, missing, (n) => Math.max(0, n)),
      upgradeChancePct: takeNum(chanceBp, GUIDE_FIELD_LABELS.upgradeChancePct, missing, (n) => clampPct(n / 100)),
      dailyCycleTon: takeNum(dailyCycle, GUIDE_FIELD_LABELS.dailyCycleTon, missing, (n) => Math.max(0, n)),
      referralRewardTon: takeNum(referral, GUIDE_FIELD_LABELS.referralRewardTon, missing, (n) => Math.max(0, n)),
      taskCommissionPct: takeNum(taskPct, GUIDE_FIELD_LABELS.taskCommissionPct, missing, (n) => clampPct(n)),
      arenaCommissionPct: takeNum(arenaBp, GUIDE_FIELD_LABELS.arenaCommissionPct, missing, (n) => clampPct(n / 100)),
      avgAdSlotTon: takeNum(adSlot, GUIDE_FIELD_LABELS.avgAdSlotTon, missing, (n) => Math.max(0, n)),
      otherPayoutsTonMonth: 0,
    },
    missing,
  };
}

function ratioStatus(income: number, payouts: number): { ratioPct: number | null; status: RatioStatus } {
  if (payouts <= 0 && income <= 0) return { ratioPct: null, status: "idle" };
  if (payouts <= 0) return { ratioPct: null, status: "ok" };
  const ratioPct = (income / payouts) * 100;
  if (ratioPct >= RATIO_TARGET_PCT) return { ratioPct, status: "ok" };
  if (ratioPct >= 100) return { ratioPct, status: "edge" };
  return { ratioPct, status: "loss" };
}

/** Расчёт за `days` суток (1 или 30). Отрицательные входы считаются нулём. */
export function computeEconomy(scenario: CalcScenario, economy: CalcEconomy, days: number): CalcPeriod {
  const d = finiteNonNeg(days) || 1;
  const monthFrac = d / DAYS_PER_MONTH;
  const players = finiteNonNeg(scenario.activePlayers);
  const minerShare = clampPct(scenario.minerSharePct) / 100;
  const hours = finiteNonNeg(scenario.minerHoursPerDay);
  const checkin = clampPct(scenario.checkinSharePct) / 100;

  const miner = players * minerShare * hours * finiteNonNeg(economy.minerRateTonPerHour) * d;
  const daily = players * checkin * (finiteNonNeg(economy.dailyCycleTon) / 7) * d;
  const referrals = finiteNonNeg(scenario.referralsPerMonth) * finiteNonNeg(economy.referralRewardTon) * monthFrac;
  const other = finiteNonNeg(economy.otherPayoutsTonMonth) * monthFrac;

  const tasks = finiteNonNeg(scenario.tasksPerDay) * finiteNonNeg(scenario.avgTaskBudgetTon) * (clampPct(economy.taskCommissionPct) / 100) * d;
  const ads = finiteNonNeg(scenario.adSlotsPerMonth) * finiteNonNeg(economy.avgAdSlotTon) * monthFrac;
  const arenaBank = finiteNonNeg(scenario.avgArenaStakeTon) * ARENA_SEATS;
  const arena = finiteNonNeg(scenario.arenaFightsPerDay) * arenaBank * (clampPct(economy.arenaCommissionPct) / 100) * d;
  // Как в Сводке: вся стоимость попытки списывается (`upgrade_burn`), и при успехе, и при неудаче.
  const upgrades = players * finiteNonNeg(scenario.upgradesPerPlayerMonth) * finiteNonNeg(economy.upgradePriceTon) * monthFrac;

  const incomeTotal = tasks + ads + arena + upgrades;
  const payoutTotal = miner + daily + referrals + other;
  const { ratioPct, status } = ratioStatus(incomeTotal, payoutTotal);

  return {
    days: d,
    income: { tasks, ads, arena, upgrades, total: incomeTotal },
    payouts: { miner, daily, referrals, other, total: payoutTotal },
    net: incomeTotal - payoutTotal,
    ratioPct,
    status,
  };
}

export function usdOf(ton: number, rate: number): number | null {
  if (!(rate > 0) || !Number.isFinite(ton) || !Number.isFinite(rate)) return null;
  return ton * rate;
}

function trimFixed(n: number, digits: number): string {
  return n.toFixed(digits).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "") || "0";
}

export function formatTon(n: number, digits = 4): string {
  if (!Number.isFinite(n)) return "—";
  const abs = Math.abs(n);
  const d = abs >= 100 ? 2 : abs >= 1 ? 3 : digits;
  const body = trimFixed(abs, d).replace(".", ",");
  return n < 0 ? `−${body}` : body;
}

export function formatUsd(n: number): string {
  if (!Number.isFinite(n)) return "—";
  const abs = Math.abs(n);
  const body = abs.toFixed(abs >= 100 ? 0 : 2).replace(/\.00$/, "");
  return n < 0 ? `−$${body}` : `$${body}`;
}

export function formatPct(n: number | null): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return `${n.toFixed(n >= 100 ? 0 : 1).replace(/\.0$/, "")}%`;
}
