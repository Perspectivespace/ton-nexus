import { describe, expect, it } from "vitest";
import {
  bpToPctLabel,
  capacityBonusPct,
  effectNowLabel,
  formatHours,
  formatTonAmount,
  levelFill,
  luckSpreadLabel,
  schemaValue,
  effectBeforeAfter,
} from "./upgradePreview";

const labels = {
  tonPerHour: "TON/ч",
  tonPerCycle: "TON за цикл",
  hours: "ч",
  noSpread: "без разброса",
  relief: "смягчает падение шанса на",
  success: "к успеху",
};

describe("upgradePreview format", () => {
  it("bp → проценты", () => {
    expect(bpToPctLabel(7500)).toBe("75%");
    expect(bpToPctLabel(4750)).toBe("47.5%");
  });

  it("TON без хвоста нулей", () => {
    expect(formatTonAmount("0.00013889")).toBe("0.00013889");
    expect(formatTonAmount("0.02000000")).toBe("0.02");
  });

  it("часы цикла", () => {
    expect(formatHours(12)).toBe("12");
    expect(formatHours(12.72)).toBe("12.72");
  });

  it("ёмкость и удача", () => {
    expect(capacityBonusPct({ multiplier: "1.20" })).toBeCloseTo(20);
    expect(luckSpreadLabel({ min_bp: 0, max_bp: 0 }, "без разброса")).toBe("без разброса");
    expect(luckSpreadLabel({ min_bp: -4, max_bp: 20 }, "без разброса")).toBe("−0.04%…+0.2%");
  });

  it("подпись эффекта и схемы", () => {
    expect(effectNowLabel("power", { ton_per_hour: "0.00018056" }, labels)).toContain("0.00018056");
    expect(schemaValue({
      key: "stability",
      level: 2,
      cap: 25,
      at_cap: false,
      effect: { relief_bp: 10, effect_ceiling_level: 11 },
      next_effect: null,
      drop_chance_bp: 150,
      success_chance_bp: 7300,
    }, labels)).toBe("+0.1% к успеху");
  });

  it("полоска уровня", () => {
    expect(levelFill(3, 6)).toBe(0.5);
    expect(levelFill(6, 6)).toBe(1);
  });

  it("было → стало для ёмкости", () => {
    expect(effectBeforeAfter(
      "capacity",
      { multiplier: "1.10", ton_per_cycle: "0.00183" },
      { multiplier: "1.20", ton_per_cycle: "0.00200" },
      { ...labels, perCycle: "за цикл" },
    )).toBe("+10% → +20% за цикл, 0.00183 → 0.002 TON за цикл");
  });
});
