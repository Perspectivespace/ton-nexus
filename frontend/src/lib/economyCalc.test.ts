import { describe, expect, it } from "vitest";
import type { GuideFacts } from "@/lib/ownerGuide";
import defaults from "@/lib/ownerGuideDefaults.fixture.json";
import {
  ARENA_SEATS,
  DAYS_PER_MONTH,
  DEFAULT_SCENARIO,
  computeEconomy,
  economyFromGuide,
  formatPct,
  formatTon,
  usdOf,
  type CalcEconomy,
  type CalcScenario,
} from "./economyCalc";

const facts = defaults as unknown as GuideFacts;

const scenario: CalcScenario = {
  ...DEFAULT_SCENARIO,
  activePlayers: 100,
  minerSharePct: 50,
  minerHoursPerDay: 10,
  upgradesPerPlayerMonth: 3,
  tasksPerDay: 10,
  avgTaskBudgetTon: 1,
  adSlotsPerMonth: 30,
  arenaFightsPerDay: 5,
  avgArenaStakeTon: 0.1,
  referralsPerMonth: 30,
  checkinSharePct: 70,
};

const economy: CalcEconomy = {
  minerRateTonPerHour: 0.001,
  upgradePriceTon: 0.02,
  upgradeChancePct: 75,
  dailyCycleTon: 0.007,
  referralRewardTon: 0.05,
  taskCommissionPct: 10,
  arenaCommissionPct: 10,
  avgAdSlotTon: 1,
  otherPayoutsTonMonth: 3,
};

describe("economyFromGuide", () => {
  it("читает живые настройки варианта A без запасных чисел", () => {
    const loaded = economyFromGuide(facts);
    expect(loaded).not.toBeNull();
    expect(loaded!.missing).toEqual([]);
    const eco = loaded!.economy;
    expect(eco.minerRateTonPerHour).toBeCloseTo(0.00013889, 8);
    expect(eco.upgradePriceTon).toBeCloseTo(0.02, 8);
    expect(eco.upgradeChancePct).toBeCloseTo(75, 5);
    expect(eco.dailyCycleTon).toBeCloseTo(0.00555, 8);
    expect(eco.referralRewardTon).toBeCloseTo(0.05, 8);
    expect(eco.taskCommissionPct).toBeCloseTo(10, 5);
    expect(eco.arenaCommissionPct).toBeCloseTo(10, 5);
    expect(eco.avgAdSlotTon).toBeCloseTo((1 + 0.5 + 0.3 + 1.5) / 4, 8);
    expect(eco.otherPayoutsTonMonth).toBe(0);
  });

  it("без ответа возвращает null, без поля ставит 0 и пишет его в missing", () => {
    expect(economyFromGuide(null)).toBeNull();
    const noSettings = economyFromGuide({ ...facts, settings: undefined });
    expect(noSettings).not.toBeNull();
    expect(noSettings!.economy.minerRateTonPerHour).toBeCloseTo(0.00013889, 8);
    expect(noSettings!.economy.dailyCycleTon).toBeCloseTo(0.00555, 8);
    expect(noSettings!.economy.upgradePriceTon).toBe(0);
    expect(noSettings!.missing).toContain("Средняя цена усиления");
    const broken = economyFromGuide({ ...facts, settings: { ...facts.settings, upgrade_base_cost: {} } });
    expect(broken!.economy.upgradePriceTon).toBe(0);
    expect(broken!.economy.minerRateTonPerHour).toBeCloseTo(0.00013889, 8);
    expect(broken!.missing).toEqual(["Средняя цена усиления"]);
  });

  it("старая city_ads без prices считает среднее по spots.*.price_day", () => {
    const oldAds = {
      ...facts,
      settings: {
        ...facts.settings,
        city_ads: {
          spots: {
            tower_line: { price_day: "1", enabled: true },
            banner_sky: { price_day: "0.5", enabled: true },
            banner_street: { price_day: "0.5", enabled: true },
            neon_left: { price_day: "0.3", enabled: true },
            neon_right: { price_day: "0.3", enabled: true },
          },
        },
      },
    };
    const loaded = economyFromGuide(oldAds);
    expect(loaded!.missing).toEqual([]);
    expect(loaded!.economy.avgAdSlotTon).toBeCloseTo((1 + 0.5 + 0.5 + 0.3 + 0.3) / 5, 8);
  });

  it("ежедневный круг читается из settings.daily_rewards, если в daily нет дней 4–6", () => {
    const shortDaily = {
      day_1: facts.daily.day_1,
      day_2: facts.daily.day_2,
      day_3: facts.daily.day_3,
      day_7: facts.daily.day_7,
    };
    const loaded = economyFromGuide({ ...facts, daily: shortDaily });
    expect(loaded!.missing).toEqual([]);
    expect(loaded!.economy.dailyCycleTon).toBeCloseTo(0.00555, 8);
  });
});

describe("computeEconomy", () => {
  it("считает статьи за день по формулам песочницы", () => {
    const day = computeEconomy(scenario, economy, 1);
    expect(day.payouts.miner).toBeCloseTo(100 * 0.5 * 10 * 0.001, 8);
    expect(day.payouts.daily).toBeCloseTo(100 * 0.7 * (0.007 / 7), 8);
    expect(day.payouts.referrals).toBeCloseTo(30 * 0.05 / DAYS_PER_MONTH, 8);
    expect(day.payouts.other).toBeCloseTo(3 / DAYS_PER_MONTH, 8);
    expect(day.income.tasks).toBeCloseTo(10 * 1 * 0.1, 8);
    expect(day.income.ads).toBeCloseTo(30 * 1 / DAYS_PER_MONTH, 8);
    expect(day.income.arena).toBeCloseTo(5 * 0.1 * ARENA_SEATS * 0.1, 8);
    expect(day.income.upgrades).toBeCloseTo(100 * 3 * 0.02 / DAYS_PER_MONTH, 8);
    expect(day.income.total).toBeCloseTo(day.income.tasks + day.income.ads + day.income.arena + day.income.upgrades, 8);
    expect(day.payouts.total).toBeCloseTo(day.payouts.miner + day.payouts.daily + day.payouts.referrals + day.payouts.other, 8);
    expect(day.net).toBeCloseTo(day.income.total - day.payouts.total, 8);
  });

  it("за 30 дней масштабирует дневные потоки и месячные статьи", () => {
    const day = computeEconomy(scenario, economy, 1);
    const month = computeEconomy(scenario, economy, 30);
    expect(month.payouts.miner).toBeCloseTo(day.payouts.miner * 30, 8);
    expect(month.income.ads).toBeCloseTo(30 * 1, 8);
    expect(month.payouts.referrals).toBeCloseTo(30 * 0.05, 8);
    expect(month.payouts.other).toBeCloseTo(3, 8);
    expect(month.income.upgrades).toBeCloseTo(100 * 3 * 0.02, 8);
  });

  it("шанс усиления на доход не влияет: списывается вся попытка", () => {
    const a = computeEconomy(scenario, { ...economy, upgradeChancePct: 10 }, 1);
    const b = computeEconomy(scenario, { ...economy, upgradeChancePct: 90 }, 1);
    expect(a.income.upgrades).toBeCloseTo(b.income.upgrades, 10);
  });

  it("отношение доход/выплаты и статусы ориентира 110%", () => {
    const ok = computeEconomy(
      { ...scenario, minerSharePct: 0, checkinSharePct: 0, referralsPerMonth: 0 },
      { ...economy, otherPayoutsTonMonth: 0, minerRateTonPerHour: 0 },
      1,
    );
    expect(ok.status).toBe("ok");

    const loss = computeEconomy(
      { ...scenario, tasksPerDay: 0, adSlotsPerMonth: 0, arenaFightsPerDay: 0, upgradesPerPlayerMonth: 0 },
      economy,
      1,
    );
    expect(loss.status).toBe("loss");
    expect(loss.ratioPct).toBe(0);

    const idle = computeEconomy(
      {
        ...scenario,
        minerSharePct: 0,
        checkinSharePct: 0,
        referralsPerMonth: 0,
        tasksPerDay: 0,
        adSlotsPerMonth: 0,
        arenaFightsPerDay: 0,
        upgradesPerPlayerMonth: 0,
      },
      { ...economy, otherPayoutsTonMonth: 0 },
      1,
    );
    expect(idle.status).toBe("idle");
    expect(idle.ratioPct).toBeNull();
  });

  it("отрицательные входы не уводят расчёт в минус по статьям", () => {
    const r = computeEconomy({ ...scenario, activePlayers: -10, tasksPerDay: -2 }, { ...economy, minerRateTonPerHour: -1 }, 1);
    expect(r.payouts.miner).toBe(0);
    expect(r.income.tasks).toBe(0);
  });
});

describe("формат", () => {
  it("доллары только при курсе больше нуля", () => {
    expect(usdOf(2, 0)).toBeNull();
    expect(usdOf(2, 5)).toBe(10);
    expect(usdOf(-1.5, 2)).toBe(-3);
  });

  it("тон и проценты без хвостовых нулей", () => {
    expect(formatTon(1.5)).toBe("1,5");
    expect(formatTon(-0.1)).toBe("−0,1");
    expect(formatPct(110)).toBe("110%");
    expect(formatPct(null)).toBe("—");
  });
});
