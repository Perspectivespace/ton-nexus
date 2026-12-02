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
  withdraw: { min_ton: "1.25" },
  ads: { min_level: 4, min_days: 2, max_days: 14, price_per_day: { line: "2", banner: "0.8", neon: "0.4", facade_screen: "3" } },
  arena: { commission_bp: 500, commission_percent: "5", stake_ton: "0.2", fill_timeout_s: 180 },
  visit: { reward_ton: "0.02", commission_bp: 2500, commission_percent: "25" },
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

const mount = () =>
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <HelpView status="ready" facts={facts} ambassador={false} lang="ru" />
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
  });
});
