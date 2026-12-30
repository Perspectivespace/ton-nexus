// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import type { OwnerUserSummary } from "@/api/ownerUsers";
import type { PayoutConfig, StaffWithdrawOut } from "@/api/hooks";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.window ??= globalThis;
});

vi.mock("@tonconnect/ui-react", () => {
  throw new Error("@tonconnect/ui-react imported statically");
});
vi.mock("virtual:tn-payout-tonconnect-ui", () => {
  throw new Error("payout TON Connect imported statically");
});
vi.mock("@/components/PayoutButton", () => ({
  default: () => <button type="button">Выплатить</button>,
}));
vi.mock("@/components/PayoutSession", () => ({
  default: ({ children }: { children: ReactNode }) => children,
}));
vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));

const m = vi.hoisted(() => ({
  me: { id: 1, is_owner: true, is_admin: true } as { id: number; is_owner: boolean; is_admin: boolean },
  pending: [] as StaffWithdrawOut[],
  summary: vi.fn(),
}));

vi.mock("@/api/hooks", async (orig) => ({
  ...(await orig<typeof import("@/api/hooks")>()),
  useMe: () => ({ data: m.me, isLoading: false }),
  usePendingWithdrawals: () => ({ data: m.pending, isLoading: false, isError: false, refetch: vi.fn() }),
  usePayoutConfig: () => ({
    data: {
      enabled: true,
      payout_wallet: "UQ" + "E".repeat(46),
      payout_wallet_raw: "0:" + "ee".repeat(32),
      network: "mainnet",
      is_owner: m.me.is_owner,
    } satisfies PayoutConfig,
    isLoading: false,
  }),
  useReviewWithdraw: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCheckPayout: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useVerifyPayoutHash: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

vi.mock("@/api/ownerUsers", async (orig) => {
  const real = await orig<typeof import("@/api/ownerUsers")>();
  return {
    ...real,
    fetchOwnerUserSummary: (...args: unknown[]) => m.summary(...args),
  };
});

vi.mock("@/components/TowerPrizesAdmin", () => ({ TowerPrizesAdmin: () => null }));
vi.mock("@/components/DepositsAdmin", () => ({ DepositsAdmin: () => null }));

import { WithdrawCard } from "./WithdrawCard";
import { WithdrawQueue } from "@/pages/WithdrawQueue";
import { accountAgeLabel, topIncomeCaption } from "./KassaOriginBlock";

const ITEM: StaffWithdrawOut = {
  id: 12,
  user_id: 7,
  amount: "0.200000000",
  wallet_address: "UQ" + "D".repeat(46),
  status: "pending",
  admin_note: null,
  created_at: "2026-12-28T09:00:00+00:00",
  reviewed_at: null,
  payout_started_at: null,
  tx_hash: null,
  paid_at: null,
  user_telegram_id: 777,
  username: "vasya",
  first_name: "Вася",
};

const SUMMARY: OwnerUserSummary = {
  user: {
    id: 7,
    username: "vasya",
    first_name: "Вася",
    last_name: null,
    created_at: "2026-12-20T10:00:00+00:00",
    referred_by: null,
    balances: [{ balance_type: "ton", amount: "0.20" }],
    has_open_withdraw: true,
  },
  reconciliation: {
    balance_type: "ton",
    current: "0.20",
    ledger_sum: "0.10",
    difference: "0.10",
    mismatch: true,
    by_type: [],
  },
  income: {
    groups: [
      { group: "referrals", label: "Рефералы", amount: "0.80", count: 4, first_at: null, last_at: null },
      { group: "tasks", label: "Задания", amount: "0.20", count: 2, first_at: null, last_at: null },
      { group: "daily", label: "Ежедневная отметка", amount: "0.05", count: 3, first_at: null, last_at: null },
    ],
    expenses: { amount: "0", count: 0, first_at: null, last_at: null },
    withdrawals: { amount: "0", count: 0, first_at: null, last_at: null },
  },
  signals: [
    { code: "referral_share", severity: "warn", text: "Рефералы дают 80% дохода.", numbers: {} },
    { code: "fast_earn", severity: "warn", text: "Быстрый заработок после регистрации.", numbers: {} },
    { code: "wallet_overlap", severity: "warn", text: "Кошелёк совпадает ещё с 1 аккаунтом.", numbers: {} },
    { code: "invitee_burst", severity: "warn", text: "Много регистраций приглашённых за сутки.", numbers: {} },
    { code: "integrity", severity: "info", text: "Счёт Честности: 500.", numbers: {} },
  ],
  integrity: { score: 500, tier: "neutral", shadow_mode: true },
};

const CLEAN: OwnerUserSummary = {
  ...SUMMARY,
  reconciliation: { ...SUMMARY.reconciliation, mismatch: false, difference: "0", ledger_sum: "0.20" },
  income: {
    ...SUMMARY.income,
    groups: [{ group: "miner", label: "Майнер", amount: "0.20", count: 8, first_at: null, last_at: null }],
  },
  signals: [{ code: "integrity", severity: "info", text: "Счёт Честности: 500.", numbers: {} }],
};

let root: Root;
let host: HTMLDivElement;

function renderCard(isOwner: boolean, item: StaffWithdrawOut = ITEM) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => {
    root.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <WithdrawCard
              item={item}
              config={{
                enabled: true,
                payout_wallet: "UQ" + "E".repeat(46),
                payout_wallet_raw: "0:" + "ee".repeat(32),
                network: "mainnet",
                is_owner: isOwner,
              }}
              isOwner={isOwner}
              onDone={() => {}}
            />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

function renderQueue() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => {
    root.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <WithdrawQueue />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

async function flush() {
  for (let i = 0; i < 20; i++) {
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
  }
}

beforeEach(() => {
  m.me = { id: 1, is_owner: true, is_admin: true };
  m.pending = [ITEM, { ...ITEM, id: 13, user_id: 8, username: "petya", first_name: "Петя" }];
  m.summary.mockReset();
  m.summary.mockImplementation((id: number) => Promise.resolve(id === 8 ? CLEAN : SUMMARY));
});

afterEach(() => {
  if (root) act(() => root.unmount());
  host?.remove();
});

describe("Касса: блок «Откуда деньги»", () => {
  it("подпись крупнейших источников и возраст аккаунта", () => {
    expect(topIncomeCaption(SUMMARY.income.groups)).toBe("Рефералы 76% · Задания 19%");
    expect(accountAgeLabel("2026-12-29T10:00:00+00:00", Date.parse("2026-12-30T10:00:00+00:00"))).toBe("1 день");
    expect(accountAgeLabel("2026-12-30T09:00:00+00:00", Date.parse("2026-12-30T10:00:00+00:00"))).toBe("меньше суток");
  });

  it("владелец видит свёрнутый блок, раскрытие показывает все группы и сигналы", async () => {
    renderCard(true);
    await flush();
    expect(host.textContent).toContain("Откуда деньги");
    expect(host.textContent).toContain("Рефералы 76% · Задания 19%");
    expect(host.textContent).toContain("Рефералы дают 80% дохода.");
    expect(host.textContent).toContain("Баланс расходится с журналом");
    expect(host.textContent).toContain("Карточка игрока");
    expect(host.querySelector('a[href="/owner/users/7"]')).toBeTruthy();
    expect(host.textContent).not.toContain("Ежедневная отметка");
    expect(host.textContent).not.toContain("Много регистраций приглашённых за сутки.");
    expect(host.textContent).not.toMatch(/telegram_id/i);

    const toggle = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Откуда деньги"));
    expect(toggle).toBeTruthy();
    await act(async () => {
      toggle!.click();
    });
    await flush();
    expect(host.textContent).toContain("Ежедневная отметка");
    expect(host.textContent).toContain("Много регистраций приглашённых за сутки.");
    expect(m.summary).toHaveBeenCalledTimes(1);
  });

  it("без warn-сигналов пишет «Сигналов нет»", async () => {
    m.summary.mockResolvedValue(CLEAN);
    renderCard(true);
    await flush();
    expect(host.textContent).toContain("Сигналов нет");
    expect(host.textContent).toContain("Майнер 100%");
    expect(host.textContent).not.toContain("Баланс расходится с журналом");
  });

  it("админ не видит блок и не запрашивает сводку", async () => {
    renderCard(false);
    await flush();
    expect(host.textContent).not.toContain("Откуда деньги");
    expect(host.textContent).not.toContain("Карточка игрока");
    expect(m.summary).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Выплатить");
  });

  it("ошибка сводки не ломает карточку и кнопки оплаты/отказа", async () => {
    m.summary.mockRejectedValue(new Error("сеть"));
    renderCard(true);
    await flush();
    expect(host.textContent).toContain("Не удалось загрузить источники дохода");
    expect(host.textContent).toContain("Выплатить");
    expect(host.textContent).toContain("Проверить");
    const more = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Хеш, отказ"));
    expect(more).toBeTruthy();
    await act(async () => {
      more!.click();
    });
    expect(host.textContent).toContain("Отклонить · возврат");
  });

  it("очередь админа не показывает блок и не зовёт сводку", async () => {
    m.me = { id: 2, is_owner: false, is_admin: true };
    renderQueue();
    await flush();
    expect(host.textContent).toContain("Касса");
    expect(host.textContent).not.toContain("Откуда деньги");
    expect(m.summary).not.toHaveBeenCalled();
  });

  it("две заявки одного игрока берут сводку из кэша", async () => {
    m.pending = [ITEM, { ...ITEM, id: 14 }];
    renderQueue();
    await flush();
    expect(host.textContent).toContain("Откуда деньги");
    expect(m.summary).toHaveBeenCalledTimes(1);
    expect(m.summary).toHaveBeenCalledWith(7);
  });
});
