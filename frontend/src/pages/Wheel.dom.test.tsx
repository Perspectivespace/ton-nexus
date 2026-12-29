// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";
import { Wheel } from "./Wheel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const wheel = {
  free_spins_per_day: 1,
  used_today: 0,
  left_today: 1,
  sectors: [
    { id: "success_plus_5", label: "+5%", weight: 8, chance_pct: 8 },
    { id: "focus_1", label: "Фокус", weight: 15, chance_pct: 15 },
    { id: "xp_small", label: "XP", weight: 25, chance_pct: 25 },
    { id: "nothing", label: "Пусто", weight: 20, chance_pct: 20 },
    { id: "ton_dust", label: "Пыль", weight: 20, chance_pct: 20 },
    { id: "block_1", label: "Запрет", weight: 12, chance_pct: 12 },
  ],
  weights_source: "settings",
  success_boost_bp: 500,
  success_boost_cap_bp: 1500,
};

const daily = {
  claimed_today: true,
  streak: 2,
  check_date: "2026-12-29",
  next_claim_at: "2026-12-29T21:00:00+00:00",
  server_time: "2026-12-29T12:00:00+00:00",
  cycle_day: 2,
  rewards: ["0.001", "0.002", "0.003", "0.004", "0.005", "0.006", "0.007"],
};

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  setLang("ru");
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
  vi.unstubAllGlobals();
  setLang("ru");
});

async function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(["wheel"], wheel);
  qc.setQueryData(["daily"], daily);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo) => {
    const url = String(input);
    if (url.includes("/wheel/status")) return new Response(JSON.stringify(wheel), { status: 200, headers: { "Content-Type": "application/json" } });
    if (url.includes("/daily/status")) return new Response(JSON.stringify(daily), { status: 200, headers: { "Content-Type": "application/json" } });
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  await act(async () => {
    root.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <Wheel />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("колесо: описания жетонов", () => {
  it("шторка шансов объясняет Фокус, Запрет и бонус и даёт кнопку в усиление", async () => {
    await mount();
    const odds = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Шансы"));
    expect(odds).toBeTruthy();
    await act(async () => {
      odds!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(document.body.textContent).toContain("Выбранный параметр выпадает вдвое чаще");
    expect(document.body.textContent).toContain("Выбранный параметр не выпадет");
    expect(document.body.textContent).toContain("+5% к шансу успеха попытки");
    expect(document.body.textContent).toContain("до +15%");
    expect(document.body.textContent).toContain("Использовать в усилении");
  });
});
