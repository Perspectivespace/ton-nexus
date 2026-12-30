// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { OwnerHistoryPage, OwnerUserList, OwnerUserSummary } from "@/api/ownerUsers";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const m = vi.hoisted(() => ({
  me: { id: 1, is_owner: true, is_admin: true } as { id: number; is_owner: boolean; is_admin: boolean },
  list: vi.fn(),
  summary: vi.fn(),
  history: vi.fn(),
}));

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));
vi.mock("@/api/hooks", () => ({
  useMe: () => ({ data: m.me, isLoading: false }),
}));
vi.mock("@/api/ownerUsers", async (orig) => {
  const real = await orig<typeof import("@/api/ownerUsers")>();
  return {
    ...real,
    fetchOwnerUsers: (...args: unknown[]) => m.list(...args),
    fetchOwnerUserSummary: (...args: unknown[]) => m.summary(...args),
    fetchOwnerUserHistory: (...args: unknown[]) => m.history(...args),
  };
});

import { OwnerUsers } from "./OwnerUsers";
import { OwnerUserCard } from "./OwnerUserCard";

const ROW = {
  id: 7,
  username: "very_long_player_name_for_wrap",
  first_name: "Игрок",
  last_name: null,
  created_at: "2026-12-20T10:00:00+00:00",
  balance: "1.25",
  income_total: "2.00",
  withdrawn_total: "0.40",
  open_withdraw_amount: "0.20",
  invitee_count: 3,
  warn_signal_count: 2,
};

const LIST: OwnerUserList = { items: [ROW], total: 2, offset: 0, limit: 30 };
const LIST2: OwnerUserList = {
  items: [{ ...ROW, id: 8, username: "second", open_withdraw_amount: null, warn_signal_count: 0 }],
  total: 2,
  offset: 1,
  limit: 30,
};

const SUMMARY: OwnerUserSummary = {
  user: {
    id: 7,
    username: "very_long_player_name_for_wrap",
    first_name: "Игрок",
    last_name: null,
    created_at: "2026-12-20T10:00:00+00:00",
    referred_by: { id: 3, username: "inviter", first_name: "Инна" },
    balances: [{ balance_type: "ton", amount: "1.25" }],
    has_open_withdraw: true,
  },
  reconciliation: {
    balance_type: "ton",
    current: "1.25",
    ledger_sum: "1.25",
    difference: "0",
    mismatch: false,
    by_type: [],
  },
  income: {
    groups: [
      { group: "tasks", label: "Задания", amount: "1.00", count: 2, first_at: null, last_at: null },
      { group: "referrals", label: "Рефералы", amount: "0.25", count: 1, first_at: null, last_at: null },
    ],
    expenses: { amount: "0.10", count: 1, first_at: null, last_at: null },
    withdrawals: { amount: "0.40", count: 1, first_at: null, last_at: null },
  },
  signals: [
    { code: "ledger_mismatch", severity: "warn", text: "Журнал и баланс расходятся.", numbers: { difference: "0.1" } },
    { code: "integrity", severity: "info", text: "Счёт Честности: 500 (neutral), теневой режим.", numbers: { score: 500 } },
  ],
  integrity: { score: 500, tier: "neutral", shadow_mode: true },
};

const HIST: OwnerHistoryPage = {
  user_id: 7,
  items: [
    {
      id: 11,
      created_at: "2026-12-21T10:00:00+00:00",
      operation_type: "credit",
      direction: "credit",
      balance_type: "tasks",
      group: "tasks",
      group_label: "Задания",
      amount: "1.00",
      balance_after: "1.25",
      description: null,
      source: { reference_type: "task", reference_id: 42, label: "Задание «Скачай»", path: "/tasks/42" },
    },
    {
      id: 10,
      created_at: "2026-12-21T09:00:00+00:00",
      operation_type: "credit",
      direction: "credit",
      balance_type: "referral",
      group: "referrals",
      group_label: "Рефералы",
      amount: "0.25",
      balance_after: "0.25",
      description: null,
      source: { reference_type: "referral_reward", reference_id: 5, label: "Приглашённый @friend", path: "/owner/users/9" },
    },
  ],
  next_cursor: 10,
};

const HIST2: OwnerHistoryPage = {
  user_id: 7,
  items: [
    {
      id: 9,
      created_at: "2026-12-20T09:00:00+00:00",
      operation_type: "debit",
      direction: "debit",
      balance_type: "withdraw",
      group: "withdrawals",
      group_label: "Вывод",
      amount: "0.20",
      balance_after: "1.05",
      description: null,
      source: { reference_type: "withdraw", reference_id: 4, label: "Заявка на вывод #4 · в обработке", path: "/withdraws", withdraw_id: 4, withdraw_status: "pending" },
    },
  ],
  next_cursor: null,
};

let root: Root;
let host: HTMLDivElement;

function render(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => {
    root.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/owner/users" element={<OwnerUsers />} />
            <Route path="/owner/users/:id" element={<OwnerUserCard />} />
          </Routes>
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
  m.list.mockReset();
  m.summary.mockReset();
  m.history.mockReset();
  m.list.mockResolvedValue(LIST);
  m.summary.mockResolvedValue(SUMMARY);
  m.history.mockImplementation((_id: number, q: { group?: string | null; cursor?: number | null }) => {
    if (q?.group === "tasks") {
      return Promise.resolve({ ...HIST, items: HIST.items.filter((x) => x.group === "tasks"), next_cursor: null });
    }
    if (q?.cursor) return Promise.resolve(HIST2);
    return Promise.resolve(HIST);
  });
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("игроки владельца", () => {
  it("игроку и админу показывает «Нет доступа»", async () => {
    m.me = { id: 2, is_owner: false, is_admin: true };
    render("/owner/users");
    await flush();
    expect(host.textContent).toContain("Нет доступа");
    expect(host.textContent).toContain("только владельцу");
    expect(m.list).not.toHaveBeenCalled();
  });

  it("владельцу показывает строку и ведёт на карточку", async () => {
    render("/owner/users");
    await flush();
    expect(host.textContent).toContain("@very_long_player_name_for_wrap");
    expect(host.textContent).toContain("1.25 TON");
    expect(host.querySelector('a[href="/owner/users/7"]')).toBeTruthy();
    expect(host.textContent).not.toContain("telegram");
  });

  it("подгружает следующую страницу", async () => {
    m.list.mockImplementation((q: { offset?: number }) => Promise.resolve(q?.offset ? LIST2 : LIST));
    render("/owner/users");
    await flush();
    const more = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Ещё"));
    expect(more).toBeTruthy();
    await act(async () => {
      more!.click();
    });
    await flush();
    expect(m.list).toHaveBeenCalledWith(expect.objectContaining({ offset: 1 }));
  });

  it("карточка фильтрует историю по группе и даёт ссылки", async () => {
    render("/owner/users/7");
    await flush();
    expect(host.textContent).toContain("Баланс сходится с журналом");
    expect(host.textContent).toContain("теневой режим");
    expect(host.textContent).toContain("Нейтрально");
    expect(host.textContent).not.toContain("neutral");
    expect(host.textContent).not.toContain("score:");
    expect(host.textContent).not.toContain("Счёт Честности");
    expect(host.querySelector('a[href="/owner/users/3"]')).toBeTruthy();
    expect(host.querySelector('a[href="/tasks/42"]')).toBeTruthy();
    expect(host.querySelector('a[href="/owner/users/9"]')).toBeTruthy();
    const groupBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Задания"));
    expect(groupBtn).toBeTruthy();
    await act(async () => {
      groupBtn!.click();
    });
    await flush();
    expect(m.history).toHaveBeenCalledWith(7, expect.objectContaining({ group: "tasks" }));
    expect(host.textContent).not.toMatch(/UQ[A-Z0-9]{10,}/);
  });

  it("карточка подгружает историю по курсору", async () => {
    render("/owner/users/7");
    await flush();
    const more = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Ещё записи"));
    expect(more).toBeTruthy();
    await act(async () => {
      more!.click();
    });
    await flush();
    expect(m.history).toHaveBeenCalledWith(7, expect.objectContaining({ cursor: 10 }));
  });
});
