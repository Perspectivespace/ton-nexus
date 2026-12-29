// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { setLang } from "@/i18n";
import { UpgradeStand } from "./UpgradeStand";
import type { MinerUpgradePreviewOut } from "@/api/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const miner = {
  power: 2, capacity: 3, acceleration: 2, luck: 2, stability: 4,
  status: "idle", pending_reward: "0", estimated_reward: "0.002", storage_cap: "0.002",
  cycle_hours: 12.72, accrued_now: "0", upgrade_cost: "0.02",
  capacity_bonus_pct: 20, luck_min_pct: -0.04, luck_max_pct: 0.2,
};

const me = {
  id: 1, telegram_id: 1, username: "p", first_name: "Игрок", balance: "1.28",
  xp: 10, level: 2, focus_tokens: 2, block_tokens: 1, success_boost_bp: 500,
  is_ambassador: false, is_admin: false, is_owner: false, is_deployer: false, can_deploy: false,
};

function preview(over: Partial<MinerUpgradePreviewOut> = {}): MinerUpgradePreviewOut {
  return {
    upgrade_cost: "0.02",
    focus_tokens: 2,
    block_tokens: 1,
    success_boost_bp: 500,
    expected_success_bp: 7800,
    stats: [
      { key: "power", level: 2, cap: 5, at_cap: false, effect: { ton_per_hour: "0.00018056" }, next_effect: { ton_per_hour: "0.00022222" }, drop_chance_bp: 4750, success_chance_bp: 7800 },
      { key: "capacity", level: 3, cap: 6, at_cap: false, effect: { multiplier: "1.20", ton_per_cycle: "0.0024" }, next_effect: { multiplier: "1.30", ton_per_cycle: "0.0026" }, drop_chance_bp: 4750, success_chance_bp: 7600 },
      { key: "acceleration", level: 2, cap: 20, at_cap: false, effect: { cycle_hours: 12.72 }, next_effect: { cycle_hours: 13.44 }, drop_chance_bp: 200, success_chance_bp: 7800 },
      { key: "luck", level: 2, cap: 20, at_cap: false, effect: { min_bp: -4, max_bp: 20 }, next_effect: { min_bp: -8, max_bp: 40 }, drop_chance_bp: 150, success_chance_bp: 7800 },
      { key: "stability", level: 4, cap: 25, at_cap: false, effect: { relief_bp: 30, effect_ceiling_level: 11 }, next_effect: { relief_bp: 40, effect_ceiling_level: 11 }, drop_chance_bp: 150, success_chance_bp: 7800 },
    ],
    ...over,
  };
}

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

async function mount(data = preview()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(["me"], me);
  qc.setQueryData(["miner"], miner);
  qc.setQueryData(["miner", "upgrade-preview", null, null], data);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo) => {
    const url = String(input);
    if (url.includes("/upgrade-preview")) {
      const focused = url.includes("use_focus_on=luck");
      const body = focused
        ? preview({
            expected_success_bp: 7700,
            stats: preview().stats.map((s) => s.key === "luck" ? { ...s, drop_chance_bp: 260 } : s.key === "power" ? { ...s, drop_chance_bp: 4300 } : s),
          })
        : data;
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/miner") && !url.includes("upgrade")) {
      return new Response(JSON.stringify(miner), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/me")) {
      return new Response(JSON.stringify(me), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/wheel/status")) {
      return new Response(JSON.stringify({
        free_spins_per_day: 1, used_today: 0, left_today: 1,
        sectors: [
          { id: "focus_1", label: "Фокус", weight: 15, chance_pct: 15 },
          { id: "block_1", label: "Запрет", weight: 12, chance_pct: 12 },
          { id: "success_plus_5", label: "+5%", weight: 8, chance_pct: 8 },
        ],
        success_boost_bp: 500,
        success_boost_cap_bp: 1500,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/miner/upgrade") && !url.includes("preview")) {
      return new Response(JSON.stringify({
        upgrade_type: "capacity", cost: "0.02", success_chance_bp: 7600,
        success: true, new_level: 4, used_focus: false, used_block_type: null, burned: false,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  await act(async () => {
    root.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <UpgradeStand />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("шторка усиления: наглядность", () => {
  it("показывает ожидаемый шанс, карточку, схему и % на плитках", async () => {
    await mount();
    expect(el.textContent).toContain("Ожидаемый шанс успеха");
    expect(el.textContent).toContain("78%");
    expect(el.textContent).not.toContain("Шанс покажет попытка");
    expect(el.textContent).toContain("Мощность");
    expect(el.textContent).toContain("Повышает добычу");
    expect(el.textContent).toContain("Что на что влияет");
    expect(el.textContent).toContain("Мощность → TON/ч");
    expect(el.textContent).toContain("47.5%");
    expect(el.textContent).toContain("Фокус: выбранный параметр выпадает вдвое чаще");
    expect(el.textContent).toContain("Жетоны: Фокус 2 · Запрет 1 · +5%");
    expect(el.textContent).toContain("где взять");
    expect(el.textContent).toContain("7-й день");
    expect(el.textContent).not.toContain("эффект Стабильности не растёт");
  });

  it("тап по плитке открывает карточку, Фокус в карточке", async () => {
    await mount();
    const luck = [...el.querySelectorAll("button.ui-stat")].find((b) => b.textContent?.includes("Удача"));
    expect(luck).toBeTruthy();
    await act(async () => {
      luck!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(el.textContent).toContain("Задаёт разброс выплаты при сборе");
    const focusBtn = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Фокус ·"));
    expect(focusBtn).toBeTruthy();
    await act(async () => {
      focusBtn!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(el.textContent).toContain("Фокус включён");
  });

  it("после успеха показывает эффект было → стало из снимка preview", async () => {
    window.matchMedia = ((q: string) => ({ matches: q.includes("prefers-reduced-motion"), media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent() { return false; }, onchange: null })) as typeof window.matchMedia;
    await mount();
    const boost = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Усилить"));
    expect(boost).toBeTruthy();
    await act(async () => {
      boost!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await act(async () => {
      await Promise.resolve();
    });
    expect(el.textContent).toContain("Ёмкость 3 → 4");
    expect(el.textContent).toContain("+20% → +30% за цикл");
    expect(el.textContent).toContain("0.0024 → 0.0026");
  });
});
