// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CityResetPanel } from "./CityResetPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const preview = {
  phrase: "СБРОСИТЬ ГОРОД",
  keep: ["Учётные записи игроков и роли команды"],
  wipe: ["Балансы TON и история операций, пополнения и выводы"],
  summary: {
    users: 12,
    nonzero_balances: 3,
    tasks: 4,
    games: 2,
    wheel_ops: 5,
    deposits: 1,
    withdraws: 1,
    promos: 2,
    ads: 1,
    tickets: 6,
    wallets: 2,
    client_errors: 0,
  },
};

vi.mock("@/api/client", () => ({
  api: vi.fn(async (path: string, options?: RequestInit) => {
    if (path === "/api/v1/admin/city-reset/preview") return preview;
    if (path === "/api/v1/admin/city-reset" && options?.method === "POST") {
      return { ok: true, city_paused: true, reason: "Перезапуск города перед стартом", checklist_active: true, reset_at: "2026-12-27T12:00:00+00:00" };
    }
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
  vi.useRealTimers();
});

async function waitForText(text: string) {
  for (let i = 0; i < 40; i++) {
    if (el.textContent?.includes(text)) return;
    await act(async () => {
      await new Promise((r) => setTimeout(r, 10));
    });
  }
}

async function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root.render(
      <QueryClientProvider client={qc}>
        <CityResetPanel />
      </QueryClientProvider>,
    );
  });
  await waitForText("Пользователи");
}

describe("мастер полного сброса", () => {
  it("показывает сводку и не пускает дальше без фразы и галочки", async () => {
    await renderPanel();
    expect(el.textContent).toContain("Полный сброс города");
    expect(el.textContent).toContain("Пользователи");
    expect(el.textContent).toContain("12");
    const next = [...el.querySelectorAll("button")].find((b) => b.textContent === "Дальше");
    expect(next).toBeTruthy();
    await act(async () => {
      next!.click();
    });
    expect(el.textContent).toContain("Контрольная фраза");
    const further = [...el.querySelectorAll("button")].find((b) => b.textContent === "Дальше") as HTMLButtonElement;
    expect(further.disabled).toBe(true);
  });

  it("на третьем шаге ждёт 3 секунды перед кнопкой сброса", async () => {
    await renderPanel();
    await waitForText("Дальше");
    await act(async () => {
      [...el.querySelectorAll("button")].find((b) => b.textContent === "Дальше")!.click();
    });
    await waitForText("Контрольная фраза");
    const input = el.querySelector("input.ui-input") as HTMLInputElement;
    const box = el.querySelector('input[type="checkbox"]') as HTMLInputElement;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
      setter?.call(input, "СБРОСИТЬ ГОРОД");
      input.dispatchEvent(new Event("input", { bubbles: true }));
      box.click();
    });
    const further = [...el.querySelectorAll("button")].find((b) => b.textContent === "Дальше") as HTMLButtonElement;
    expect(further.disabled).toBe(false);
    vi.useFakeTimers();
    await act(async () => {
      further.click();
    });
    const resetBtn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Выполнить полный сброс") as HTMLButtonElement;
    expect(resetBtn.disabled).toBe(true);
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    expect(resetBtn.disabled).toBe(false);
  });
});
