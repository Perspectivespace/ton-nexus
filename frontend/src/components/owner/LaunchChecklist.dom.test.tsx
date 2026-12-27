// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LaunchChecklist, LaunchChecklistCompact } from "./LaunchChecklist";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const active = {
  active: true,
  reset_at: "2026-12-27T12:00:00+00:00",
  auto: [{ id: "city_pause", label: "Пауза города", ok: true, detail: "Город на паузе" }],
  manual: [{ id: "help", label: "Проверить /help", done: false }],
  city_paused: true,
  can_edit: true,
};

vi.mock("@/api/client", () => ({
  api: vi.fn(async (path: string) => {
    if (path === "/api/v1/admin/launch-checklist") return active;
    throw new Error(`unexpected ${path}`);
  }),
}));

let root: Root;
let el: HTMLDivElement;
beforeEach(() => {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

describe("чеклист перед запуском", () => {
  it("показывает автопроверки, ручной пункт и кнопку скрытия", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await act(async () => {
      root.render(
        <QueryClientProvider client={qc}>
          <LaunchChecklist />
        </QueryClientProvider>,
      );
    });
    for (let i = 0; i < 40 && !el.textContent?.includes("Чеклист перед запуском"); i++) {
      await act(async () => {
        await new Promise((r) => setTimeout(r, 10));
      });
    }
    expect(el.textContent).toContain("Чеклист перед запуском");
    expect(el.textContent).toContain("Пауза города");
    expect(el.textContent).toContain("Проверить /help");
    expect(el.textContent).toContain("Завершить и скрыть чеклист");
  });

  it("на деплое даёт ссылку в кабинет владельца", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await act(async () => {
      root.render(
        <MemoryRouter>
          <QueryClientProvider client={qc}>
            <LaunchChecklistCompact canOpenOwner />
          </QueryClientProvider>
        </MemoryRouter>,
      );
    });
    for (let i = 0; i < 40 && !el.querySelector("a"); i++) {
      await act(async () => {
        await new Promise((r) => setTimeout(r, 10));
      });
    }
    expect(el.querySelector("a")?.getAttribute("href")).toBe("/owner#launch-checklist");
  });
});
