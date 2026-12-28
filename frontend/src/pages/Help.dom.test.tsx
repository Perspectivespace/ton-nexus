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

const mount = (f: HelpFacts = facts) =>
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <HelpView status="ready" facts={f} ambassador={false} lang="ru" />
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
