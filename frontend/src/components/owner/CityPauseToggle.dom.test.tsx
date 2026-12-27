// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CityPauseToggle } from "./CityPauseToggle";
import { CityPauseBanner } from "./CityPauseBanner";
import { MemoryRouter } from "react-router-dom";
import type { MeOut } from "@/api/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@/api/client", () => ({
  api: vi.fn(async (path: string, options?: RequestInit) => {
    if (path === "/api/v1/city-pause" && (!options || !options.method || options.method === "GET")) {
      return { paused: true, reason: "ремонт", can_toggle: true };
    }
    if (path === "/api/v1/city-pause" && options?.method === "PUT") {
      const body = JSON.parse(String(options.body));
      return { paused: body.paused, reason: body.reason, can_toggle: true };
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
});

describe("переключатель и плашка паузы", () => {
  it("показывает статус на паузе и поле причины", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await act(async () => {
      root.render(
        <QueryClientProvider client={qc}>
          <CityPauseToggle />
        </QueryClientProvider>,
      );
    });
    await act(async () => {
      await Promise.resolve();
    });
    expect(el.textContent).toContain("Пауза города");
    expect(el.textContent).toContain("Город открыт");
    expect(el.textContent).toContain("На паузе");
    expect(el.querySelector("input")?.getAttribute("maxLength") ?? el.querySelector("input")?.getAttribute("maxlength")).toBe("180");
  });

  it("плашка ведёт к переключателю владельца", async () => {
    const me = { is_owner: true, can_deploy: false } as MeOut;
    await act(async () => {
      root.render(
        <MemoryRouter>
          <CityPauseBanner me={me} />
        </MemoryRouter>,
      );
    });
    expect(el.textContent).toContain("Город на паузе (видно только владельцу и деплоеру)");
    expect(el.querySelector("a")?.getAttribute("href")).toBe("/owner#city-pause");
  });
});
