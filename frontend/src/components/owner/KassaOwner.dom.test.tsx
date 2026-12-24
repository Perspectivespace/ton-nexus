// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import type { KassaPeriod, KassaSummaryOut } from "@/api/hooks";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE_DATA: KassaSummaryOut = {
  period: "7d",
  period_start: "2026-12-17T21:00:00+00:00",
  generated_at: "2026-12-24T08:00:00+00:00",
  money: {
    deposits_ton: "150",
    withdrawals_paid_ton: "40",
    net_flow_ton: "110",
    all_time_deposits_ton: "300",
    all_time_withdrawals_paid_ton: "80",
    internal_balance_ton: "220",
    onchain_balance_ton: "225.5",
    diff_ton: "5.5",
    onchain: {
      status: "ok",
      network: "mainnet",
      total_ton: "225.5",
      wallets: [
        { key: "deposit", label: "Кошелёк пополнений", balance_ton: "125.5" },
        { key: "payout", label: "Кошелёк выплат", balance_ton: "100" },
      ],
      fetched_at: "2026-12-24T08:00:00+00:00",
      cached: false,
      note: null,
    },
  },
  income: {
    task_commissions_ton: "12",
    partner_fees_ton: "5",
    city_ads_ton: "18",
    arena_commission_ton: "3.5",
    upgrade_burn_ton: "9.5",
    total_ton: "48",
  },
  payouts: {
    miner_ton: "10",
    daily_ton: "2",
    prize_wheel_ton: "3",
    promo_ton: "4",
    achievement_ton: "5",
    tower_prize_ton: "6",
    platform_tasks_ton: "2",
    total_ton: "32",
  },
  net_economy_ton: "16",
  liabilities: {
    user_balances_ton: "120",
    withdraw_holds_ton: "25",
    task_escrow_ton: "15",
    arena_holds_ton: "4",
    city_ads_holds_ton: "6",
    miner_pending_ton: "1.5",
    achievements_pending_ton: "5",
    tower_prizes_unpaid_ton: "3.5",
    total_ton: "180",
  },
  queues: {
    withdraw_pending_count: 3,
    withdraw_pending_ton: "25",
    withdraw_large_count: 1,
    withdraw_large_threshold_ton: "10",
    deposits_unmatched_count: 2,
    deposits_unmatched_ton: "3.2",
  },
  reserve: {
    target_pct: 110,
    ratio_pct: 125.3,
    status: "ok",
    source: "onchain",
    base_ton: "225.5",
    liabilities_ton: "180",
  },
};

const m = vi.hoisted(() => ({
  data: null as KassaSummaryOut | null,
  lastPeriod: "" as string,
  refresh: vi.fn(),
}));

vi.mock("@/api/hooks", () => ({
  useOwnerKassa: (period: KassaPeriod) => {
    m.lastPeriod = period;
    return { data: m.data, isLoading: false, error: null };
  },
  useOwnerKassaRefresh: () => ({ mutate: m.refresh, isPending: false }),
}));

import { KassaOwner } from "./KassaOwner";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  m.data = BASE_DATA;
  m.lastPeriod = "";
  m.refresh.mockClear();
});

afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

describe("дашборд «Касса» (вкладка «Сводка»)", () => {
  it("показывает резерв, сверку с блокчейном, экономику, обязательства и очереди", () => {
    act(() =>
      root.render(
        <MemoryRouter>
          <KassaOwner />
        </MemoryRouter>,
      ),
    );
    const txt = el.textContent || "";
    expect(txt).toContain("125.3%");
    expect(txt).toContain("блокчейн (toncenter)");
    expect(txt).toContain("Кошелёк пополнений");
    expect(txt).toContain("Кошелёк выплат");
    expect(txt).toContain("+5.5 TON");
    expect(txt).toContain("Доход минус выплаты");
    expect(txt).toContain("+16 TON");
    expect(txt).toContain("180 TON");
    expect(txt).toContain("крупных: 1");
    expect(txt).toContain("Незачисленные пополнения");
  });

  it("переключает период и вызывает принудительное обновление", () => {
    act(() =>
      root.render(
        <MemoryRouter>
          <KassaOwner />
        </MemoryRouter>,
      ),
    );
    expect(m.lastPeriod).toBe("7d");
    const btn30 = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("30 дней"))!;
    act(() => btn30.click());
    expect(m.lastPeriod).toBe("30d");

    const btnRef = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Обновить"))!;
    act(() => btnRef.click());
    expect(m.refresh).toHaveBeenCalledWith("30d");
  });

  it("мягко показывает откат на учёт БД при недоступном toncenter", () => {
    m.data = {
      ...BASE_DATA,
      money: {
        ...BASE_DATA.money,
        onchain_balance_ton: null,
        diff_ton: null,
        onchain: {
          status: "unavailable",
          network: "mainnet",
          total_ton: null,
          wallets: [],
          fetched_at: null,
          cached: false,
          note: "Не удалось получить баланс кошельков из toncenter. Резерв посчитан по учёту БД.",
        },
      },
      reserve: {
        ...BASE_DATA.reserve,
        source: "internal",
        base_ton: "220",
        ratio_pct: 122.2,
      },
    };
    act(() =>
      root.render(
        <MemoryRouter>
          <KassaOwner />
        </MemoryRouter>,
      ),
    );
    const txt = el.textContent || "";
    expect(txt).toContain("учёт БД (запасной расчёт)");
    expect(txt).toContain("Не удалось получить баланс кошельков из toncenter");
  });
});
