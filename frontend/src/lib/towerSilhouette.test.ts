/** Кромка света на башне — тонкая полоса у бока силуэта, а не весь силуэт (иначе без копии кадра башня — плоская заливка). */
import { describe, expect, it } from "vitest";
import { TOWER_SILHOUETTE, towerRim } from "./towerSilhouette";

const pts = (poly: string) =>
  poly
    .replace(/^polygon\(|\)$/g, "")
    .split(",")
    .map((p) => p.trim().split(/\s+/).map((v) => parseFloat(v)));
// площадь многоугольника в «процентах²» (формула шнурка)
const area = (poly: string) => {
  const p = pts(poly);
  return Math.abs(p.reduce((a, [x, y], i) => a + x * p[(i + 1) % p.length][1] - p[(i + 1) % p.length][0] * y, 0)) / 2;
};

describe("towerRim", () => {
  for (const tier of [1, 2, 3, 4]) {
    it(`облик ${tier}: полоса узкая и снаружи силуэта, с нужной стороны`, () => {
      const sil = area(TOWER_SILHOUETTE[tier]);
      for (const side of ["l", "r"] as const) {
        const rim = towerRim(tier, side, 0.42);
        // полоса — малая доля силуэта (кромка), а не силуэт целиком
        expect(area(rim)).toBeGreaterThan(0);
        expect(area(rim)).toBeLessThan(sil * 0.05);
        const xs = pts(rim).map(([x]) => x);
        const sx = pts(TOWER_SILHOUETTE[tier]).map(([x]) => x);
        if (side === "r") expect(Math.max(...xs)).toBeCloseTo(Math.max(...sx) + 0.42, 1);
        else expect(Math.min(...xs)).toBeCloseTo(Math.min(...sx) - 0.42, 1);
      }
    });
  }

  it("inset: полоса начинается внутри силуэта на inset (от нарисованного края) и выходит наружу на d − inset", () => {
    for (const tier of [1, 2, 3, 4]) {
      const sx = pts(TOWER_SILHOUETTE[tier]).map(([x]) => x);
      const l = pts(towerRim(tier, "l", 0.3, 0.28)).map(([x]) => x);
      const r = pts(towerRim(tier, "r", 0.3, 0.28)).map(([x]) => x);
      expect(Math.min(...l)).toBeCloseTo(Math.min(...sx) - 0.02, 1);
      expect(Math.max(...r)).toBeCloseTo(Math.max(...sx) + 0.02, 1);
      expect(area(towerRim(tier, "l", 0.3, 0.28))).toBeLessThan(area(TOWER_SILHOUETTE[tier]) * 0.05);
    }
  });
});

describe("TOWER_SILHOUETTE T1", () => {
  it("снят по маске: корона ~21.8 %, достаточно точек для гладкой кромки, низ кадра — две точки", () => {
    const p = pts(TOWER_SILHOUETTE[1]);
    expect(p.length).toBeGreaterThan(60);
    expect(Math.min(...p.map(([, y]) => y))).toBeCloseTo(21.8, 1);
    expect(p.filter(([, y]) => y >= 100).length).toBe(2);
  });
});

describe("TOWER_SILHOUETTE T2–T4", () => {
  // верх силуэта — корона (без антенн и шпилей), снят по маске неба: scripts/city-art/t2_t4_light_frames.py --poly N
  const crown: Record<number, number> = { 2: 270, 3: 278, 4: 282 };
  for (const tier of [2, 3, 4]) {
    it(`облик ${tier}: снят по маске — верх у короны, гладкий край, низ кадра — две точки`, () => {
      const p = pts(TOWER_SILHOUETTE[tier]);
      expect(p.length).toBeGreaterThan(60);
      // запас 2 px над первой строкой короны (12.8 px кадра = 1 %)
      expect(Math.min(...p.map(([, y]) => y))).toBeCloseTo(((crown[tier] - 2) / 1280) * 100, 1);
      expect(p.filter(([, y]) => y >= 100).length).toBe(2);
    });
    it(`облик ${tier}: башня ~ в середине кадра и не шире прежнего силуэта с ореолом`, () => {
      const xs = pts(TOWER_SILHOUETTE[tier])
        .filter(([, y]) => y < 54)
        .map(([x]) => x);
      expect(Math.min(...xs)).toBeGreaterThan(42);
      expect(Math.max(...xs)).toBeLessThan(73);
    });
  }
});

