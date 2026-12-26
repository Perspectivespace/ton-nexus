// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";
import type { ReportItem, ReportList } from "@/api/reports";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const OPEN: ReportItem = {
  id: 12,
  task_id: 42,
  task_title: "Подпишись на канал",
  task_status: "active",
  author: { id: 9, telegram_id: 90, username: "author", first_name: "Автор" },
  reporter: { id: 3, telegram_id: 30, username: "player", first_name: "Игрок" },
  reason: "scam",
  reason_label: "Обман или мошенничество",
  comment: "просит пароль",
  status: "open",
  resolution_note: null,
  resolved_by: null,
  resolved_at: null,
  created_at: "2026-12-26T08:00:00+00:00",
};

const m = vi.hoisted(() => ({
  me: { id: 1, is_owner: true, is_admin: true, is_ambassador: false } as {
    id: number;
    is_owner: boolean;
    is_admin: boolean;
    is_ambassador: boolean;
  },
  resolve: vi.fn(),
  reports: {
    items: [] as ReportItem[],
    total: 0,
    open_count: 0,
    limit: 50,
    offset: 0,
    status: "open",
  } as ReportList,
}));

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));
vi.mock("@/api/hooks", () => ({
  useMe: () => ({ data: m.me, isLoading: false }),
  usePendingSubmissions: () => ({ data: [], isLoading: false, isError: false, isFetching: false, refetch: vi.fn() }),
  usePendingTaskApprovals: () => ({ data: [], isError: false }),
  useApproveTask: () => ({ mutate: vi.fn(), isPending: false }),
  useRejectTask: () => ({ mutate: vi.fn(), isPending: false }),
  useReviewSubmission: () => ({ mutateAsync: vi.fn(), isError: false, error: null }),
}));
vi.mock("@/api/reports", async (orig) => ({
  ...(await orig<typeof import("@/api/reports")>()),
  useAdminReports: () => ({
    data: m.reports,
    isLoading: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  }),
  useResolveReport: () => ({ mutateAsync: m.resolve, isPending: false }),
}));

import { Inbox } from "./Inbox";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  m.me = { id: 1, is_owner: true, is_admin: true, is_ambassador: false };
  m.reports = { items: [OPEN], total: 1, open_count: 1, limit: 50, offset: 0, status: "open" };
  m.resolve.mockReset();
  m.resolve.mockResolvedValue({ id: 12, status: "accepted", resolution_note: null, resolved_by_id: 1, resolved_at: "" });
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

async function mount(url = "/inbox") {
  await act(async () => {
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[url]}>
          <ToastProvider>
            <Inbox />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("Inbox — очередь жалоб", () => {
  it("владелец видит вкладку «Жалобы» и карточку открытой жалобы", async () => {
    await mount("/inbox?tab=reports");
    expect(el.textContent).toContain("Жалобы");
    expect(el.textContent).toContain("Жалоба #12");
    expect(el.textContent).toContain("Обман или мошенничество");
    expect(el.textContent).toContain("Подпишись на канал");
    expect(el.textContent).toContain("@author");
    expect(el.textContent).toContain("@player");
    expect(el.textContent).toContain("просит пароль");
    expect(el.textContent).toContain("Принято");
    expect(el.textContent).toContain("Отклонить");
  });

  it("админ тоже видит вкладку жалоб", async () => {
    m.me = { id: 2, is_owner: false, is_admin: true, is_ambassador: false };
    await mount("/inbox?tab=reports");
    expect(el.textContent).toContain("Жалоба #12");
  });

  it("амбассадор не видит вкладку «Жалобы»", async () => {
    m.me = { id: 3, is_owner: false, is_admin: false, is_ambassador: true };
    await mount("/inbox?tab=reports");
    expect(el.textContent).not.toContain("Жалоба #12");
    expect(el.textContent).not.toContain("Принято");
    expect([...el.querySelectorAll('[role="tab"]')].map((n) => n.textContent).join(" ")).not.toContain("Жалобы");
  });

  it("«Принято» отправляет accepted и обновляет очередь", async () => {
    await mount("/inbox?tab=reports");
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Принято")!;
    await act(async () => btn.click());
    expect(m.resolve).toHaveBeenCalledWith({ id: 12, decision: "accepted", note: null });
  });

  it("«Отклонить» отправляет rejected", async () => {
    await mount("/inbox?tab=reports");
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Отклонить")!;
    await act(async () => btn.click());
    expect(m.resolve).toHaveBeenCalledWith({ id: 12, decision: "rejected", note: null });
  });
});
