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
};

const m = vi.hoisted(() => ({
  tasks: [] as TaskOut[],
}));

vi.mock("@/api/hooks", () => ({
  useMe: () => ({ data: { id: 1, is_owner: false, level: 3 } }),
  useTasks: () => ({ data: m.tasks, isLoading: false, error: null, isFetching: false }),
}));
vi.mock("@/components/DailyCheckIn", () => ({ DailyCheckIn: () => null }));
vi.mock("@/components/PromoPanel", () => ({ PromoPanel: () => null }));
vi.mock("@/components/RatingLinks", () => ({ TasksTopLink: () => null }));

import { Tasks } from "./Tasks";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  m.tasks = [{ ...BASE }];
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
          <Tasks />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

describe("Tasks — статус своей заявки в ленте", () => {
  it("доступное задание без метки проверки", async () => {
    await mount();
    expect(el.textContent).toContain("Подпишись на канал");
    expect(el.textContent).not.toContain("На проверке");
    expect(el.textContent).not.toContain("Выполнено");
  });

  it("на проверке показывает статус", async () => {
    m.tasks = [{ ...BASE, my_status: "pending" }];
    await mount();
    expect(el.textContent).toContain("На проверке");
  });

  it("выполненное показывает статус", async () => {
    m.tasks = [{ ...BASE, my_status: "approved" }];
    await mount();
    expect(el.textContent).toContain("Выполнено");
  });
});
