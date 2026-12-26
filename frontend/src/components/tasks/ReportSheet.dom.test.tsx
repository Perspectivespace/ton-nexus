// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import { setLang } from "@/i18n";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const m = vi.hoisted(() => ({
  create: vi.fn(),
}));
vi.mock("@/api/reports", async (orig) => ({
  ...(await orig<typeof import("@/api/reports")>()),
  useCreateReport: () => ({ mutateAsync: m.create, isPending: false }),
}));

import { ReportSheet } from "./ReportSheet";

let root: Root;
let host: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  m.create.mockReset();
  sessionStorage.clear();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

async function mount(onSent = vi.fn(), onClose = vi.fn()) {
  await act(async () => {
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <ReportSheet open taskId={7} onClose={onClose} onSent={onSent} />
      </QueryClientProvider>,
    );
  });
  await act(async () => {
    await new Promise((r) => setTimeout(r, 30));
  });
  return { onSent, onClose };
}

const radios = () => [...document.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
const sendBtn = () => document.querySelector<HTMLButtonElement>(".s-foot button")!;
const click = async (el: HTMLElement) => act(async () => el.click());
const typeIn = (ta: HTMLTextAreaElement, v: string) => {
  const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  act(() => {
    set.call(ta, v);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  });
};

describe("ReportSheet", () => {
  it("шесть причин, без выбора отправка закрыта", async () => {
    await mount();
    expect(radios().map((r) => r.textContent)).toEqual([
      "Спам или реклама",
      "Обман или мошенничество",
      "Не соответствует описанию / невыполнимо",
      "Опасные действия или сбор личных данных",
      "Запрещённый или оскорбительный контент",
      "Другое",
    ]);
    expect(sendBtn().disabled).toBe(true);
  });

  it("«Другое» без комментария нельзя отправить, с комментарием — можно", async () => {
    const { onSent } = await mount();
    m.create.mockResolvedValue({ id: 1, task_id: 7, reason: "other", status: "open", created_at: "" });
    await click(radios()[5]);
    expect(sendBtn().disabled).toBe(true);
    expect(document.body.textContent).toContain("Для «Другое» нужен комментарий");
    typeIn(document.querySelector("textarea")!, "подозрительная ссылка");
    expect(sendBtn().disabled).toBe(false);
    await click(sendBtn());
    expect(m.create).toHaveBeenCalledWith({ reason: "other", comment: "подозрительная ссылка" });
    expect(onSent).toHaveBeenCalled();
  });

  it("409 показывает «Вы уже жаловались на это задание»", async () => {
    await mount();
    m.create.mockRejectedValue(new ApiError(409, JSON.stringify({ code: "duplicate", message: "dup" })));
    await click(radios()[0]);
    await click(sendBtn());
    expect(document.body.textContent).toContain("Вы уже жаловались на это задание");
  });

  it("429 too_soon показывает понятный лимит, без общего тоста", async () => {
    await mount();
    m.create.mockRejectedValue(new ApiError(429, JSON.stringify({ code: "too_soon", message: "wait" })));
    await click(radios()[1]);
    await click(sendBtn());
    expect(document.body.textContent).toContain("Подождите минуту перед новой жалобой");
  });
});
