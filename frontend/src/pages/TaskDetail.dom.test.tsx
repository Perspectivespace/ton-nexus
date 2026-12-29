// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const TASK = {
  id: 42,
  title: "Подпишись на канал",
  description: "Открой ссылку",
  task_type: "visit",
  target_url: "https://example.org",
  reward: "0.0200",
  total_slots: 10,
  filled_slots: 1,
  status: "active",
  min_level: 1,
  xp_reward: 5,
  creator_id: 9,
  my_status: null as string | null,
  publish_cost: null as string | null,
};

const m = vi.hoisted(() => ({
  me: { id: 1, is_owner: false, level: 3 } as { id: number; is_owner: boolean; level: number },
  openLink: vi.fn(),
}));

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  useScreenBack: () => {},
}));
vi.mock("@/api/hooks", () => ({
  useMe: () => ({ data: m.me }),
  useTask: () => ({ data: TASK, isLoading: false, error: null }),
  useTaskSubmit: () => ({ mutateAsync: vi.fn(), isPending: false, isSuccess: false, isError: false, error: null }),
  useTaskBuy: () => ({ mutateAsync: vi.fn(), isPending: false, isError: false, error: null, data: null }),
  useProofUpload: () => ({ mutateAsync: vi.fn(), isPending: false, isError: false, error: null }),
  usePublishTask: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/lib/openExternalLink", () => ({
  openExternalLink: m.openLink,
}));

import { TaskDetail } from "./TaskDetail";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  sessionStorage.clear();
  m.me = { id: 1, is_owner: false, level: 3 };
  TASK.my_status = null;
  TASK.status = "active";
  TASK.publish_cost = null;
  TASK.target_url = "https://example.org";
  m.openLink.mockReset();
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
        <MemoryRouter initialEntries={["/tasks/42"]}>
          <ToastProvider>
            <Routes>
              <Route path="/tasks/:id" element={<TaskDetail />} />
            </Routes>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("TaskDetail — кнопка «Пожаловаться»", () => {
  it("на чужом задании кнопка есть", async () => {
    await mount();
    expect(el.textContent).toContain("Пожаловаться");
  });

  it("на своём задании кнопки нет", async () => {
    m.me = { id: 9, is_owner: false, level: 3 };
    await mount();
    expect(el.textContent).not.toContain("Пожаловаться");
    expect(el.textContent).toContain("ваше задание");
  });
});

describe("TaskDetail — статус своей заявки", () => {
  it("доступное задание показывает кнопку сдачи", async () => {
    await mount();
    expect(el.textContent).toContain("Сдать на проверку");
    expect(el.textContent).toContain("готово к сдаче");
  });

  it("на проверке: статус, без кнопки сдачи", async () => {
    TASK.my_status = "pending";
    await mount();
    expect(el.textContent).toContain("На проверке");
    expect(el.textContent).not.toContain("Сдать на проверку");
  });

  it("выполнено: статус, без кнопки сдачи", async () => {
    TASK.my_status = "approved";
    await mount();
    expect(el.textContent).toContain("Выполнено");
    expect(el.textContent).not.toContain("Сдать на проверку");
  });
});

describe("TaskDetail — черновик", () => {
  it("вместо «Задание неактивно» пишет, что задание ещё не опубликовано", async () => {
    TASK.status = "draft";
    TASK.publish_cost = "0.22";
    await mount();
    expect(el.textContent).toContain("Задание ещё не опубликовано");
    expect(el.textContent).not.toContain("Задание неактивно");
    expect(el.textContent).not.toContain("Сдать на проверку");
  });
});

describe("TaskDetail — ссылка задания", () => {
  it("кнопка открывает ссылку через общий хелпер, без target=_blank", async () => {
    TASK.target_url = "https://t.me/nexus_channel";
    await mount();
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Открыть ссылку задания"));
    expect(btn).toBeTruthy();
    expect(el.querySelector('a[target="_blank"]')).toBeNull();
    await act(async () => {
      btn!.click();
    });
    expect(m.openLink).toHaveBeenCalledWith("https://t.me/nexus_channel");
  });
});
