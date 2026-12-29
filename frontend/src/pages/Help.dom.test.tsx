// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { HelpFacts } from "@/api/hooks";
import { setLang } from "@/i18n";
import { HelpView } from "./Help";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const facts: HelpFacts = {
  deposit: { enabled: true, min_ton: "0.4", max_ton: "10000" },
  withdraw: { min_ton: "1.25", max_per_request_ton: "50", daily_per_user_ton: "20", cooldown_hours: 24, linked_wallet_only: true },
  ads: { min_level: 4, min_days: 2, max_days: 14, price_per_day: { line: "2", banner: "0.8", neon: "0.4", facade_screen: "3" } },
  arena: { commission_bp: 500, commission_percent: "5", stake_ton: "0.2", fill_timeout_s: 180 },
  visit: { reward_ton: "0.02", commission_bp: 2500, commission_percent: "25" },
  miner: {
    base_rate_ton_per_hour: "0.0002",
    caps: { power: 8, capacity: 9, acceleration: 11, luck: 12, stability: 13 },
    level_max: 53,
    boost_base_ton: "0.07",
    boost_step_ton: "0.03",
    boost_chance_percent: "60",
  },
  daily: {
    days: ["0.001", "0.002", "0.003", "0.004", "0.005", "0.006", "0.007"],
    min_ton: "0.001",
    max_ton: "0.007",
    week_total_ton: "0.028",
  },
  referral: { reward_ton: "0.08", target_level: 4 },
};

let root: Root;
let el: HTMLDivElement;
beforeEach(() => {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
  setLang("ru");
});

const mount = (f: HelpFacts = facts, extra: { minerPreview?: import("@/api/types").MinerUpgradePreviewOut; wheel?: import("@/api/hooks").WheelStatus } = {}) =>
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <HelpView status="ready" facts={f} ambassador={false} lang="ru" minerPreview={extra.minerPreview} wheel={extra.wheel} />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
const head = (id: string) => el.querySelector<HTMLButtonElement>(`[data-sec="${id}"] .hp-acc-hd`)!;
const body = (id: string) => document.getElementById(head(id).getAttribute("aria-controls")!)!;
const openIds = () => [...el.querySelectorAll<HTMLElement>("[data-sec]")].filter((s) => s.querySelector('[aria-expanded="true"]')).map((s) => s.dataset.sec);

describe("Помощь — аккордеон", () => {
  it("открыт один раздел; тап по другому закрывает прежний, повторный тап сворачивает", () => {
    setLang("ru");
    mount();
    expect(openIds()).toEqual(["balance"]);
    expect(body("balance").hidden).toBe(false);
    expect(body("arena").hidden).toBe(true);

    act(() => head("arena").click());
    expect(openIds()).toEqual(["arena"]);
    expect(body("balance").hidden).toBe(true);
    expect(body("arena").textContent).toContain("3 минуты");

    act(() => head("arena").click());
    expect(openIds()).toEqual([]);
    expect(el.querySelectorAll('[role="region"]:not([hidden])').length).toBe(0);
  });

  it("шапка раздела — кнопка с подписью региона", () => {
    setLang("ru");
    mount();
    const h = head("tasks");
    expect(h.tagName).toBe("BUTTON");
    expect(body("tasks").getAttribute("aria-labelledby")).toBe(h.id);
    expect(h.textContent).toContain("Задания");
    expect(h.textContent).toContain("Три вида, сдача и проверка");
  });

  it("EN: те же разделы и числа", () => {
    setLang("en");
    mount();
    expect(el.textContent).toContain("Key numbers");
    expect(el.textContent).toContain("Withdraw from");
    expect(head("balance").textContent).toContain("Balance");
    expect(el.textContent).toContain("Didn't find an answer?");
    expect(el.textContent).not.toContain("Помощь");
    const b = body("balance").textContent!;
    expect(b).toContain("Per request up to");
    expect(b).toContain("Daily limit (MSK)");
    expect(b).toContain("Between requests");
    expect(b).toContain("24 h");
    expect(b).toContain("Withdrawals go only to that wallet.");
  });

  it("EN: лимит 0 скрыт, любой адрес", () => {
    setLang("en");
    mount({ ...facts, withdraw: { min_ton: "1.25", max_per_request_ton: "50", daily_per_user_ton: "0", cooldown_hours: 0, linked_wallet_only: false } });
    const b = body("balance").textContent!;
    expect(b).toContain("Per request up to");
    expect(b).not.toContain("Daily limit");
    expect(b).not.toContain("Between requests");
    expect(b).toContain("a TON address you enter in the form");
  });

  it("майнер: живые цифры; задания: заметка про жалобу", () => {
    setLang("ru");
    mount();
    act(() => head("miner").click());
    expect(openIds()).toEqual(["miner"]);
    const m = body("miner").textContent!;
    expect(m).toContain("Базовая добыча");
    expect(m).toContain("0.0002");
    expect(m).toContain("TON/ч");
    expect(m).toContain("Мощность");
    expect(m).toContain("8 ур.");
    expect(m).toContain("53 ур.");
    expect(m).toContain("0.07");
    expect(m).toContain("60%");
    expect(m).toContain("День 1");
    expect(m).toContain("0.028");
    expect(m).toContain("Фокус: выбранный параметр выпадает вдвое чаще");
    expect(m).toContain("Запрет: выбранный параметр не выпадет");
    expect(m).toContain("7-й день");

    act(() => head("tasks").click());
    expect(body("tasks").textContent).toContain("Пожаловаться");
    expect(body("tasks").textContent).toContain("модераторы");
  });

  it("EN: Miner & Rewards and Report note", () => {
    setLang("en");
    mount();
    expect(head("miner").textContent).toContain("Miner & Rewards");
    act(() => head("miner").click());
    const m = body("miner").textContent!;
    expect(m).toContain("Base mining");
    expect(m).toContain("0.0002");
    expect(m).toContain("TON/h");
    expect(m).toContain("Power");
    expect(m).toContain("8 lvl");
    expect(m).toContain("53 lvl");
    expect(m).toContain("60%");
    expect(m).toContain("Day 1");
    expect(m).toContain("Week total");
    expect(m).toContain("0.028");
    act(() => head("tasks").click());
    expect(body("tasks").textContent).toContain("Report");
    expect(body("tasks").textContent).toContain("Moderators");
  });

  it("майнер: схема с живыми числами игрока", () => {
    setLang("ru");
    mount(facts, {
      minerPreview: {
        upgrade_cost: "0.02",
        focus_tokens: 1,
        block_tokens: 0,
        success_boost_bp: 0,
        expected_success_bp: 7500,
        stats: [
          { key: "power", level: 2, cap: 5, at_cap: false, effect: { ton_per_hour: "0.00018" }, next_effect: { ton_per_hour: "0.00022" }, drop_chance_bp: 4750, success_chance_bp: 7500 },
          { key: "capacity", level: 3, cap: 6, at_cap: false, effect: { multiplier: "1.20", ton_per_cycle: "0.0024" }, next_effect: { multiplier: "1.30", ton_per_cycle: "0.0026" }, drop_chance_bp: 4750, success_chance_bp: 7400 },
          { key: "acceleration", level: 2, cap: 20, at_cap: false, effect: { cycle_hours: 12.72 }, next_effect: { cycle_hours: 13.44 }, drop_chance_bp: 200, success_chance_bp: 7500 },
          { key: "luck", level: 2, cap: 20, at_cap: false, effect: { min_bp: -4, max_bp: 20 }, next_effect: { min_bp: -8, max_bp: 40 }, drop_chance_bp: 150, success_chance_bp: 7500 },
          { key: "stability", level: 4, cap: 25, at_cap: false, effect: { relief_bp: 12 }, next_effect: { relief_bp: 16 }, drop_chance_bp: 150, success_chance_bp: 7500 },
        ],
      },
      wheel: {
        free_spins_per_day: 1, used_today: 0, left_today: 1,
        sectors: [
          { id: "focus_1", label: "Фокус", weight: 15, chance_pct: 15 },
          { id: "block_1", label: "Запрет", weight: 12, chance_pct: 12 },
          { id: "success_plus_5", label: "+5%", weight: 8, chance_pct: 8 },
        ],
        success_boost_bp: 500,
        success_boost_cap_bp: 1500,
      },
    });
    act(() => head("miner").click());
    const m = body("miner").textContent!;
    expect(m).toContain("Что на что влияет");
    expect(m).toContain("Мощность → TON/ч");
    expect(m).toContain("0.00018");
    expect(m).toContain("+5% к шансу успеха");
    expect(m).toContain("до +15%");
    expect(m).toContain("15%");
  });

  it("приглашения: живые цифры; EN те же числа", () => {
    setLang("ru");
    mount();
    act(() => head("invite").click());
    expect(openIds()).toEqual(["invite"]);
    expect(body("invite").textContent).toContain("0.08");
    expect(body("invite").textContent).toContain("4 ур.");
    setLang("en");
    mount();
    expect(head("invite").textContent).toContain("Invite friends");
    act(() => head("invite").click());
    expect(body("invite").textContent).toContain("0.08");
    expect(body("invite").textContent).toContain("4 lvl");
  });
});
