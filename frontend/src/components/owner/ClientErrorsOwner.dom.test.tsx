// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { ClientErrorItem, ClientErrorsOut, ClientErrorsScope } from "@/api/hooks";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const recentItem: ClientErrorItem = {
  id: 1,
  kind: "error",
  message: "fresh boom",
  route: "/miner",
  build: "b1",
  platform: "ios",
  count: 2,
  users: 1,
  first_seen_at: "2026-12-26T10:00:00+00:00",
  last_seen_at: "2026-12-27T10:00:00+00:00",
};

const oldItem: ClientErrorItem = {
  id: 2,
  kind: "rejection",
  message: "old boom",
  route: "/wheel",
  build: "b0",
  platform: "android",
  count: 5,
  users: 2,
  first_seen_at: "2026-12-01T10:00:00+00:00",
  last_seen_at: "2026-12-10T10:00:00+00:00",
};

const ARCHIVE_ONLY: ClientErrorsOut = {
  groups: 1,
  events: 5,
  groups_24h: 0,
  groups_7d: 0,
  items: [],
};

const ARCHIVE_ALL: ClientErrorsOut = {
  ...ARCHIVE_ONLY,
  items: [oldItem],
};

const WITH_RECENT: ClientErrorsOut = {
  groups: 2,
  events: 7,
  groups_24h: 1,
  groups_7d: 1,
  items: [recentItem],
};

const m = vi.hoisted(() => ({
  scope: "recent" as ClientErrorsScope,
  data: null as ClientErrorsOut | null,
  clear: vi.fn(),
  toast: vi.fn(),
}));

vi.mock("@/api/hooks", () => ({
  useClientErrors: (scope: ClientErrorsScope = "recent") => {
    m.scope = scope;
    return { data: m.data, isLoading: false, error: null, refetch: vi.fn(), isFetching: false };
  },
  useClientErrorDetail: () => ({ data: null, isLoading: false }),
  useClientErrorsClear: () => ({ mutate: m.clear, isPending: false }),
}));

vi.mock("@/components/ui", async () => {
  const actual = await vi.importActual<typeof import("@/components/ui")>("@/components/ui");
  return { ...actual, useToast: () => m.toast };
});

import { ClientErrorsOwner } from "./ClientErrorsOwner";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  m.scope = "recent";
  m.data = ARCHIVE_ONLY;
  m.clear.mockReset();
  m.toast.mockReset();
});

afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

function render() {
  act(() => root.render(<ClientErrorsOwner />));
}

describe("блок «Ошибки приложения»", () => {
  it("по умолчанию просит 7 дней и не показывает старые записи", () => {
    render();
    expect(m.scope).toBe("recent");
    const txt = el.textContent || "";
    expect(txt).toContain("За последние 7 дней ошибок нет");
    expect(txt).not.toContain("old boom");
    expect(txt).toContain("Архив · 1");
    expect(txt).toContain("Очистить");
  });

  it("в архиве показывает все сохранённые записи", () => {
    render();
    m.data = ARCHIVE_ALL;
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Архив"))!;
    act(() => btn.click());
    expect(m.scope).toBe("all");
    expect(el.textContent || "").toContain("old boom");
  });

  it("очистка идёт через встроенное подтверждение, без window.confirm", () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    m.data = WITH_RECENT;
    render();
    const clearBtn = [...el.querySelectorAll("button")].find((b) => b.textContent === "Очистить")!;
    act(() => clearBtn.click());
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(el.textContent || "").toContain("Очистить список?");
    const yes = [...el.querySelectorAll("button")].find((b) => b.textContent === "Да, очистить")!;
    act(() => yes.click());
    expect(m.clear).toHaveBeenCalled();
    const opts = m.clear.mock.calls[0][1] as { onSuccess: (r: { deleted: number }) => void };
    act(() => opts.onSuccess({ deleted: 2 }));
    expect(m.toast).toHaveBeenCalledWith(expect.objectContaining({ kind: "ok", title: "Список очищен" }));
    confirmSpy.mockRestore();
  });
});
