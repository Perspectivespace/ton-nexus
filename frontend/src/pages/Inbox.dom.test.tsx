// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";
import type { ReportItem, ReportList } from "@/api/reports";
import type { OwnerTicketItem, OwnerTicketList } from "@/api/support";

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

const OPEN_TICKET: OwnerTicketItem = {
  id: 7,
  status: "open",
  category: "bug",
  message: "кнопка вывода не нажимается",
  reply_text: null,
  has_screenshot: true,
  created_at: "2026-12-26T08:00:00+00:00",
  replied_at: null,
  updated_at: "2026-12-26T08:00:00+00:00",
  author: { id: 3, username: "player", display_name: "Игрок" },
};

const m = vi.hoisted(() => ({
  me: { id: 1, is_owner: true, is_admin: true, is_ambassador: false } as {
    id: number;
    is_owner: boolean;
    is_admin: boolean;
    is_ambassador: boolean;
  },
  resolve: vi.fn(),
  reply: vi.fn(),
  close: vi.fn(),
  reports: {
    items: [] as ReportItem[],
    total: 0,
    open_count: 0,
    limit: 50,
    offset: 0,
    status: "open",
  } as ReportList,
  tickets: {
    items: [] as OwnerTicketItem[],
    total: 0,
    limit: 50,
    status: "open",
    open_count: 0,
    answered_count: 0,
    closed_count: 0,
    total_count: 0,
  } as OwnerTicketList,
  submissions: [] as Array<{
    id: number;
    task_id: number;
    user_id: number;
    status: string;
    proof_text: string | null;
    proof_url: string | null;
    review_note: string | null;
    username?: string | null;
    first_name?: string | null;
  }>,
}));

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));
vi.mock("@/api/hooks", () => ({
  useMe: () => ({ data: m.me, isLoading: false }),
  usePendingSubmissions: () => ({ data: m.submissions, isLoading: false, isError: false, isFetching: false, refetch: vi.fn() }),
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
vi.mock("@/api/support", async (orig) => ({
  ...(await orig<typeof import("@/api/support")>()),
  useOwnerTickets: () => ({
    data: m.tickets,
    isLoading: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  }),
  useOwnerTicketReply: () => ({ mutateAsync: m.reply, isPending: false }),
  useOwnerTicketClose: () => ({ mutateAsync: m.close, isPending: false }),
}));

import { Inbox } from "./Inbox";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  m.me = { id: 1, is_owner: true, is_admin: true, is_ambassador: false };
  m.submissions = [];
  m.reports = { items: [OPEN], total: 1, open_count: 1, limit: 50, offset: 0, status: "open" };
  m.tickets = {
    items: [OPEN_TICKET],
    total: 1,
    limit: 50,
    status: "open",
    open_count: 1,
    answered_count: 0,
    closed_count: 0,
    total_count: 1,
  };
  m.resolve.mockReset();
  m.resolve.mockResolvedValue({ id: 12, status: "accepted", resolution_note: null, resolved_by_id: 1, resolved_at: "" });
  m.reply.mockReset();
  m.reply.mockResolvedValue({ ticket: { ...OPEN_TICKET, status: "answered", reply_text: "смотрим" }, delivered: true });
  m.close.mockReset();
  m.close.mockResolvedValue({ ...OPEN_TICKET, status: "closed" });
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

describe("Inbox — очередь тикетов", () => {
  it("владелец видит вкладку «Тикеты» и карточку открытого тикета", async () => {
    await mount("/inbox?tab=tickets");
    expect(el.textContent).toContain("Тикеты");
    expect(el.textContent).toContain("Тикет #7");
    expect(el.textContent).toContain("Баг");
    expect(el.textContent).toContain("@player");
    expect(el.textContent).toContain("кнопка вывода не нажимается");
    expect(el.textContent).toContain("Скриншот отправлен в чат поддержки");
    expect(el.textContent).toContain("Отправить ответ");
    expect(el.textContent).toContain("Закрыть");
  });

  it("админ не видит вкладку «Тикеты»", async () => {
    m.me = { id: 2, is_owner: false, is_admin: true, is_ambassador: false };
    await mount("/inbox?tab=tickets");
    expect(el.textContent).not.toContain("Тикет #7");
    expect([...el.querySelectorAll('[role="tab"]')].map((n) => n.textContent).join(" ")).not.toContain("Тикеты");
  });

  it("«Отправить ответ» шлёт текст и expected_status", async () => {
    await mount("/inbox?tab=tickets");
    const ta = el.querySelector("textarea")!;
    const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
    await act(async () => {
      set.call(ta, "Проверяем платёж");
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Отправить ответ")!;
    await act(async () => btn.click());
    expect(m.reply).toHaveBeenCalledWith({ id: 7, text: "Проверяем платёж", expectedStatus: "open" });
  });

  it("«Закрыть» вызывает закрытие тикета", async () => {
    await mount("/inbox?tab=tickets");
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Закрыть")!;
    await act(async () => btn.click());
    expect(m.close).toHaveBeenCalledWith(7);
  });
});

const SUB = {
  id: 44,
  task_id: 12,
  user_id: 190,
  status: "pending",
  proof_text: "подписался",
  proof_url: null,
  review_note: null,
  username: "neonfox",
  first_name: "Маша",
};

describe("Inbox — кто сдал", () => {
  it("показывает @username и мелкий #id вместо «пользователь #N»", async () => {
    m.submissions = [SUB];
    await mount();
    expect(el.textContent).toContain("@neonfox");
    expect(el.textContent).toContain("#190");
    expect(el.textContent).not.toContain("пользователь #190");
  });

  it("без username показывает имя", async () => {
    m.submissions = [{ ...SUB, username: null, first_name: "Петя" }];
    await mount();
    expect(el.textContent).toContain("Петя");
    expect(el.textContent).toContain("#190");
  });

  it("владельцу имя — ссылка на карточку игрока", async () => {
    m.me = { id: 1, is_owner: true, is_admin: true, is_ambassador: false };
    m.submissions = [SUB];
    await mount();
    expect(el.querySelector('a[href="/owner/users/190"]')?.textContent).toBe("@neonfox");
  });

  it("админу и автору имя без ссылки на карточку", async () => {
    m.me = { id: 2, is_owner: false, is_admin: true, is_ambassador: false };
    m.submissions = [SUB];
    await mount();
    expect(el.textContent).toContain("@neonfox");
    expect(el.querySelector('a[href="/owner/users/190"]')).toBeNull();

    m.me = { id: 9, is_owner: false, is_admin: false, is_ambassador: true };
    await mount();
    expect(el.textContent).toContain("@neonfox");
    expect(el.querySelector('a[href="/owner/users/190"]')).toBeNull();
  });
});
