// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { setLang } from "@/i18n";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@/lib/backButton", async (orig) => ({
  ...(await orig<typeof import("@/lib/backButton")>()),
  pushBack: (handler: () => void) => {
    (globalThis as { __proofBack?: () => void }).__proofBack = handler;
    return () => {
      (globalThis as { __proofBack?: () => void }).__proofBack = undefined;
    };
  },
}));

vi.mock("@/api/hooks", () => ({
  useProofImage: () => ({ url: "blob:proof-test", isLoading: false, error: null }),
}));

import { ProofImage } from "./ProofUpload";

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
  document.body.style.overflow = "";
});

async function mount() {
  await act(async () => {
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <ProofImage proofId={5} state="available" />
      </QueryClientProvider>,
    );
  });
}

describe("ProofImage — просмотр внутри приложения", () => {
  it("превью не ведёт во внешнюю вкладку и открывает оверлей", async () => {
    await mount();
    expect(el.querySelector("a[target='_blank']")).toBeNull();
    expect(el.textContent).toContain("Нажмите, чтобы увеличить");
    const preview = el.querySelector("button.proof-open") as HTMLButtonElement;
    expect(preview).toBeTruthy();
    await act(async () => preview.click());
    const viewer = document.querySelector("[data-testid='proof-viewer']");
    expect(viewer).toBeTruthy();
    expect(viewer?.querySelector("img")?.getAttribute("src")).toBe("blob:proof-test");
    const close = document.querySelector("[data-testid='proof-viewer'] .ui-x") as HTMLButtonElement;
    expect(close).toBeTruthy();
    expect(close.getAttribute("aria-label")).toBe("Закрыть просмотр");
  });

  it("закрывается кнопкой и системной «Назад»", async () => {
    await mount();
    await act(async () => (el.querySelector("button.proof-open") as HTMLButtonElement).click());
    expect(document.querySelector("[data-testid='proof-viewer']")).toBeTruthy();
    await act(async () => (document.querySelector("[data-testid='proof-viewer'] .ui-x") as HTMLButtonElement).click());
    expect(document.querySelector("[data-testid='proof-viewer']")).toBeNull();

    await act(async () => (el.querySelector("button.proof-open") as HTMLButtonElement).click());
    expect(document.querySelector("[data-testid='proof-viewer']")).toBeTruthy();
    await act(async () => (globalThis as { __proofBack?: () => void }).__proofBack?.());
    expect(document.querySelector("[data-testid='proof-viewer']")).toBeNull();
  });

  it("двойной тап увеличивает картинку", async () => {
    await mount();
    await act(async () => (el.querySelector("button.proof-open") as HTMLButtonElement).click());
    const stage = document.querySelector(".proof-lb-stage") as HTMLDivElement;
    const tap = () => {
      const down = new Event("pointerdown", { bubbles: true });
      const up = new Event("pointerup", { bubbles: true });
      Object.assign(down, { pointerId: 1, clientX: 40, clientY: 80 });
      Object.assign(up, { pointerId: 1, clientX: 40, clientY: 80 });
      stage.dispatchEvent(down);
      stage.dispatchEvent(up);
    };
    await act(async () => {
      tap();
      tap();
    });
    expect(Number(stage.getAttribute("data-scale"))).toBeGreaterThan(1);
  });
});
