import { describe, expect, it } from "vitest";
import { fillGuide, guideTokens, guideVars, ruNum, UNKNOWN, type GuideFacts } from "./ownerGuide";
import { CALC_PATH, CHAPTERS } from "./ownerGuideContent";

const facts: GuideFacts = {
  deposit: { enabled: true, min_ton: "0.1" },
  payout: { enabled: true },
  withdraw: {
    min_ton: "0.2",
    max_per_request_ton: "50",
    daily_per_user_ton: "20",
    cooldown_hours: 24,
    linked_wallet_only: true,
    review_threshold_ton: "10",
    mode: "manual",
    alerts_enabled: true,
    alert_threshold_ton: "10",
  },
  miner: { ton_per_hour: "0.00013889" },
  daily: {
    day_1: { ton: "0.0003", xp: 5, focus: 0 },
    day_2: { ton: "0.00045", xp: 8, focus: 0 },
    day_3: { ton: "0.0006", xp: 10, focus: 0 },
    day_4: { ton: "0.00075", xp: 12, focus: 0 },
    day_5: { ton: "0.0009", xp: 15, focus: 0 },
    day_6: { ton: "0.00105", xp: 18, focus: 0 },
    day_7: { ton: "0.0015", xp: 25, focus: 1 },
  },
};

const allText = () =>
  CHAPTERS.flatMap((c) =>
    c.blocks.flatMap((b) => {
      if ("text" in b) return [b.text];
      if ("items" in b) return b.items.map((x) => (typeof x === "string" ? x : x.title + x.sub));
      if ("rows" in b) return b.rows.flat();
      return [];
    }),
  ).join("\n");

describe("гид владельца: значения из настроек", () => {
  it("числа по-русски, без хвостовых нулей", () => {
    expect(ruNum("0.00013889")).toBe("0,00013889");
    expect(ruNum("0.200000")).toBe("0,2");
    expect(ruNum("10")).toBe("10");
    expect(ruNum(undefined)).toBe(UNKNOWN);
    expect(ruNum("abc")).toBe(UNKNOWN);
  });

  it("считает производные значения", () => {
    const v = guideVars(facts);
    expect(v["w.eff"]).toBe("20 TON");
    expect(v["w.cooldown"]).toBe("24 ч");
    expect(v["w.review"]).toBe("от 10 TON");
    expect(v["miner.rate"]).toBe("0,00013889");
    expect(v["miner.month"]).toBe("0,1");
    expect(v["daily.week"]).toBe("0,00555");
    expect(v["dep.state"]).toBe("включено");
  });

  it("выключенные лимиты и пороги подписаны словами", () => {
    const v = guideVars({
      ...facts,
      withdraw: { ...facts.withdraw, max_per_request_ton: "0", daily_per_user_ton: "0", cooldown_hours: 0, review_threshold_ton: "0" },
    });
    expect(v["w.max"]).toBe("без ограничения");
    expect(v["w.eff"]).toBe("без ограничения");
    expect(v["w.cooldown"]).toBe("без паузы");
    expect(v["w.review"]).toBe("выключена");
  });

  it("без данных на месте числа «…», запасных чисел нет", () => {
    expect(fillGuide("Минимум {w.min} TON", guideVars(null))).toBe(`Минимум ${UNKNOWN} TON`);
    expect(fillGuide("{нет.такого}", guideVars(facts))).toBe("{нет.такого}");
  });

  it("все метки в тексте глав известны", () => {
    const known = new Set(Object.keys(guideVars(facts)));
    const used = guideTokens(allText());
    expect(used.length).toBeGreaterThan(5);
    for (const k of used) expect(known.has(k), k).toBe(true);
  });

  it("в тексте глав нет записанных чисел настроек и длинных тире", () => {
    const text = allText();
    for (const n of ["0,00013889", "0.00013889", "0,00035", "24 ч", "50 TON", "20 TON", "10 TON", "0,2 TON"]) {
      expect(text.includes(n), n).toBe(false);
    }
    expect(text.includes("\u2014")).toBe(false);
  });

  it("главы гида: настройки сразу после «С чего начать», ссылка на калькулятор", () => {
    expect(CHAPTERS.map((c) => c.id)).toEqual([
      "start", "limits", "miner", "upgrade", "rewards", "tasks", "ads", "games", "levels", "wallets", "money", "kassa",
    ]);
    const money = CHAPTERS.find((c) => c.id === "money")!;
    expect(money.blocks.some((b) => b.t === "link" && b.href === CALC_PATH)).toBe(true);
  });
});
