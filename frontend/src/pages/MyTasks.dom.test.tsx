// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { setLang } from "@/i18n";
import type { TaskOut } from "@/api/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE: TaskOut = {
  id: 7,
  title: "Черновик визита",
  description: "Открой ссылку",
  task_type: "visit",
  target_url: "https://example.org",
  reward: "0.0200",
  total_slots: 10,
  filled_slots: 0,
  status: "draft",
  min_level: 1,
  xp_reward: 5,
  creator_id: 1,
};

const m = vi.hoisted(() => ({
  tasks: [] as TaskOut[],
  loading: false,
  error: null as Error | null,
}));

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));
vi.mock("@/api/hooks", () => ({
  useMyTasks: () => ({ data: m.tasks, isLoading: m.loading, error: m.error }),
}));

import { MyTasks } from "./MyTasks";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  m.tasks = [];
  m.loading = false;
  m.error = null;
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

async function mount() {
  await act(async () => {
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <MyTasks />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("MyTasks", () => {
  it("пустое состояние", async () => {
    await mount();
    expect(el.textContent).toContain("Мои задания");
    expect(el.textContent).toContain("У вас пока нет заданий");
    expect(el.querySelector('a[href="/tasks/new"]')).toBeTruthy();
  });

  it("черновик сверху, статус и переход в карточку", async () => {
    m.tasks = [
      { ...BASE },
      { ...BASE, id: 8, title: "Уже в ленте", status: "active", filled_slots: 2 },
    ];
    await mount();
    const titles = [...el.querySelectorAll("h2")].map((n) => n.textContent);
    expect(titles[0]).toBe("Черновик визита");
    expect(el.textContent).toContain("черновик");
    expect(el.textContent).toContain("активно");
    expect(el.querySelector('a[href="/tasks/7"]')).toBeTruthy();
    expect(el.querySelector('a[href="/tasks/8"]')).toBeTruthy();
  });

  it("английские подписи", async () => {
    setLang("en");
    m.tasks = [{ ...BASE, status: "pending_approval", title: "Visit draft" }];
    await mount();
    expect(el.textContent).toContain("My tasks");
    expect(el.textContent).toContain("pending approval");
  });
});
