import { describe, expect, it } from "vitest";
import { SETTINGS } from "@/lib/settingsMeta";
import { bpToPct, chapterForSetting, DESCRIBED_KEYS, fracToPct, guideCardId, guideCardUrl, SETTINGS_CHAPTERS } from "./ownerGuideSettings";
import { parseGuideHash } from "./ownerGuideContent";
import defaults from "./ownerGuideDefaults.fixture.json";

const settings = defaults.settings as Record<string, unknown>;

describe("описания настроек владельца", () => {
  it("описана каждая настройка кабинета «Экономика» и «Достижения»", () => {
    const cabinet = [...Object.keys(SETTINGS), "achievements"].sort();
    const described = DESCRIBED_KEYS.filter((k) => k !== "promos").sort();
    expect(described).toEqual(cabinet);
    expect(new Set(DESCRIBED_KEYS).size).toBe(DESCRIBED_KEYS.length);
  });

  it("названия совпадают с кабинетом", () => {
    for (const ch of SETTINGS_CHAPTERS) for (const it of ch.items) {
      if (it.key === "promos" || it.key === "achievements") continue;
      expect(it.title, it.key).toBe(SETTINGS[it.key].title);
    }
  });

  it("у каждой настройки есть описание, влияние изменения и текущие значения", () => {
    for (const ch of SETTINGS_CHAPTERS) for (const it of ch.items) {
      expect(it.does.length, it.key).toBeGreaterThan(20);
      if (!it.off) {
        expect(it.up, it.key).toBeTruthy();
        expect(it.down, it.key).toBeTruthy();
      }
      const rows = it.values(settings);
      expect(rows.length, it.key).toBeGreaterThan(0);
      for (const [k, v] of rows) {
        expect(v, `${it.key}: ${k}`).not.toContain("…");
        expect(v, `${it.key}: ${k}`).not.toMatch(/NaN|undefined|null/);
      }
    }
  });

  it("без данных вместо значений «…»", () => {
    for (const ch of SETTINGS_CHAPTERS) for (const it of ch.items) {
      if (it.key === "promos") continue;
      expect(it.values({}).some(([, v]) => v.includes("…")), it.key).toBe(true);
    }
  });

  it("текущие значения по умолчанию из настроек", () => {
    const all = Object.fromEntries(SETTINGS_CHAPTERS.flatMap((c) => c.items.map((i) => [i.key, Object.fromEntries(i.values(settings))])));
    expect(all.miner_base_rate["Скорость"]).toBe("0,00013889 TON/ч");
    expect(all.miner_power_mult["За 1 уровень"]).toBe("30%");
    expect(all.miner_capacity_mult["За 1 уровень"]).toBe("10%");
    expect(all.upgrade_base_cost["Цена"]).toBe("0,02 TON");
    expect(all.upgrade_success_base_bp["Базовый шанс"]).toBe("75%");
    expect(all.soft_caps["Сумма потолков (максимум уровня майнера)"]).toBe("76");
    expect(all.daily_rewards["За полный круг"]).toBe("0,00555 TON");
    expect(all.achievements["Сумма наград всех включённых ступеней"]).toBe("11,51 TON");
    expect(all.withdraw_limits["Максимум за заявку"]).toBe("50 TON");
    expect(all.ton_payouts["Кошелёк выплат"]).toBe("не задан");
  });

  it("проценты из долей и базисных пунктов", () => {
    expect(fracToPct("0.30")).toBe("30");
    expect(fracToPct("0.125")).toBe("12,5");
    expect(bpToPct(7500)).toBe("75");
    expect(bpToPct(-100)).toBe("−1");
    expect(bpToPct(undefined)).toBe("…");
  });

  it("в описаниях нет длинных тире", () => {
    expect(JSON.stringify(SETTINGS_CHAPTERS.map((c) => [c.lead, c.items.map((i) => [i.does, i.up, i.down, i.risk, i.off, i.partial, i.fields])])).includes("\u2014")).toBe(false);
  });

  it("каждая настройка кабинета ведёт на существующий якорь карточки в гиде", () => {
    const keys = [...Object.keys(SETTINGS), "achievements", "promos"];
    for (const key of keys) {
      const ch = chapterForSetting(key);
      expect(ch, key).toBeTruthy();
      const url = guideCardUrl(key);
      expect(url).toBe(`/owner-guide#${guideCardId(key)}`);
      const parsed = parseGuideHash(`#${guideCardId(key)}`);
      expect(parsed).toEqual({ chapterId: ch, cardKey: key });
    }
    expect(parseGuideHash("#miner")).toEqual({ chapterId: "miner", cardKey: null });
    expect(parseGuideHash("#card-nonexistent")).toEqual({ chapterId: null, cardKey: null });
    expect(parseGuideHash("")).toEqual({ chapterId: null, cardKey: null });
  });
});
