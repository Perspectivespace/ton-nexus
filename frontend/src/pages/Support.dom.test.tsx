// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/api/client";
import { checkScreenshot, parseTicketError, type TicketItem } from "@/api/support";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const m = vi.hoisted(() => ({
  create: vi.fn(),
  stats: { open_count: 3, answered_count: 2, closed_count: 7, total_count: 12 },
}));
vi.mock("@/api/support", async (orig) => ({
  ...(await orig<typeof import("@/api/support")>()),
  useCreateTicket: () => ({ mutateAsync: m.create, isPending: false }),
  useSupportStats: () => ({ data: m.stats, isLoading: false, error: null, refetch: vi.fn(), isFetching: false }),
}));

import { SupportForm, TicketList, ticketErrorText } from "./Support";
import { SupportOwner } from "@/components/owner/SupportOwner";

let root: Root;
let el: HTMLDivElement;
beforeEach(() => {
  setLang("ru");
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  m.create.mockReset();
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

const mount = (node: React.ReactNode) =>
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ToastProvider>{node}</ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );

const typeIn = (ta: HTMLTextAreaElement, v: string) => {
  const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  act(() => {
    set.call(ta, v);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  });
};
const sendBtn = () => [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Отправить"))!;
const radio = (label: string) => [...el.querySelectorAll<HTMLButtonElement>('[role="radio"]')].find((b) => b.textContent === label)!;
const file = (name: string, type: string, size: number) => {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
};
const pickFile = (f: File) => {
  const input = el.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, "files", { value: [f], configurable: true });
  act(() => input.dispatchEvent(new Event("change", { bubbles: true })));
};

describe("скриншот: проверка до отправки", () => {
  it("JPEG, PNG, WebP до 5 МБ — да; другое, пустое и больше 5 МБ — нет", () => {
    expect(checkScreenshot({ type: "image/png", size: 1000 })).toBeNull();
    expect(checkScreenshot({ type: "image/jpeg", size: 5 * 1024 * 1024 })).toBeNull();
    expect(checkScreenshot({ type: "image/webp", size: 10 })).toBeNull();
    expect(checkScreenshot({ type: "image/jpg", size: 10 })).toBeNull();
    expect(checkScreenshot({ type: "image/gif", size: 10 })).toBe("bad_type");
    expect(checkScreenshot({ type: "", size: 10 })).toBe("bad_type");
    expect(checkScreenshot({ type: "image/png", size: 0 })).toBe("empty_file");
    expect(checkScreenshot({ type: "image/png", size: 5 * 1024 * 1024 + 1 })).toBe("too_large");
  });
});

describe("ошибки API тикетов", () => {
  it("429 too_soon и daily_limit — свои тексты; строка — общий текст", () => {
    const soon = parseTicketError(new ApiError(429, JSON.stringify({ code: "too_soon", message: "…" })));
    expect(soon).toMatchObject({ status: 429, code: "too_soon" });
    expect(ticketErrorText(soon)).toBe("Подождите 3 минуты перед новым обращением");
    expect(ticketErrorText(parseTicketError(new ApiError(429, JSON.stringify({ code: "daily_limit", message: "" }))))).toContain("за сутки");
    expect(ticketErrorText(parseTicketError(new ApiError(500, "Internal Server Error")))).toContain("Что-то пошло не так");
    expect(ticketErrorText(parseTicketError(new TypeError("Failed to fetch")))).toContain("Нет связи");
    setLang("en");
    expect(ticketErrorText(soon)).toBe("Wait 3 minutes before sending another ticket");
  });
});

describe("форма обращения", () => {
  it("кнопка ждёт тему и 5 символов; отправка — категория, текст и скриншот; форма очищается", async () => {
    m.create.mockResolvedValue({ id: 41, category: "payment", status: "open", has_screenshot: true, created_at: "2026-11-29T10:00:00Z" });
    mount(<SupportForm />);
    expect(sendBtn().disabled).toBe(true);
    expect(el.textContent).toContain("Выберите тему обращения");
    act(() => radio("Пополнение и вывод").click());
    const ta = el.querySelector("textarea")!;
    typeIn(ta, "abc");
    expect(sendBtn().disabled).toBe(true);
    expect(el.textContent).toContain("Минимум 5 символов");
    typeIn(ta, "  Не пришло пополнение  ");
    expect(sendBtn().disabled).toBe(false);
    const shot = file("s.png", "image/png", 2048);
    pickFile(shot);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(el.textContent).toContain("s.png");
    await act(async () => sendBtn().click());
    expect(m.create).toHaveBeenCalledWith({ category: "payment", message: "  Не пришло пополнение  ", screenshot: shot });
    expect(document.body.textContent).toContain("Обращение #41 отправлено");
    expect(el.querySelector("textarea")!.value).toBe("");
    expect(radio("Пополнение и вывод").getAttribute("aria-checked")).toBe("false");
  });

  it("неподходящий файл не прикрепляется и объясняет почему", () => {
    mount(<SupportForm />);
    pickFile(file("a.gif", "image/gif", 100));
    expect(el.textContent).toContain("Нужна картинка JPG, PNG или WebP");
    pickFile(file("big.png", "image/png", 6 * 1024 * 1024));
    expect(el.textContent).toContain("Файл больше 5 МБ");
    expect(el.textContent).not.toContain("big.png");
  });

  it("429 too_soon — плашка с текстом, текст обращения не теряется", async () => {
    m.create.mockRejectedValue(new ApiError(429, JSON.stringify({ code: "too_soon", message: "Подождите" })));
    mount(<SupportForm initial={{ category: "bug" }} />);
    typeIn(el.querySelector("textarea")!, "Кнопка не нажимается");
    await act(async () => sendBtn().click());
    const alert = el.querySelector(".sp-err.rate")!;
    expect(alert.textContent).toContain("Подождите 3 минуты");
    expect(el.querySelector("textarea")!.value).toBe("Кнопка не нажимается");
  });

  it("больше 2000 символов — ошибка поля и кнопка закрыта", () => {
    mount(<SupportForm initial={{ category: "idea" }} />);
    typeIn(el.querySelector("textarea")!, "a".repeat(2001));
    expect(sendBtn().disabled).toBe(true);
    expect(el.textContent).toMatch(/Не больше 2\s000 символов/);
  });
});

const items: TicketItem[] = [
  { id: 3, category: "payment", message: "Где вывод?", has_screenshot: true, status: "answered", reply_text: "Вывод ушёл, проверьте кошелёк", replied_at: "2026-11-29T12:00:00Z", created_at: "2026-11-29T10:00:00Z" },
  { id: 2, category: "bug", message: "Экран завис", has_screenshot: false, status: "open", reply_text: null, replied_at: null, created_at: "2026-11-28T10:00:00Z" },
  { id: 1, category: "idea", message: "Добавьте тёмную карту", has_screenshot: false, status: "closed", reply_text: null, replied_at: null, created_at: "2026-11-27T10:00:00Z" },
];

describe("список обращений", () => {
  it("статусы, тема, номер, «со скриншотом» и ответ поддержки", () => {
    mount(<TicketList items={items} />);
    const t = el.textContent!;
    expect(t).toContain("Есть ответ");
    expect(t).toContain("Открыто");
    expect(t).toContain("Закрыто");
    expect(t).toContain("Пополнение и вывод");
    expect(t).toContain("#3");
    expect(t).toContain("со скриншотом");
    expect(t).toContain("Ответ поддержки");
    expect(t).toContain("Вывод ушёл, проверьте кошелёк");
    expect(el.querySelectorAll(".sp-reply").length).toBe(1);
  });
  it("пусто — подсказка", () => {
    mount(<TicketList items={[]} />);
    expect(el.textContent).toContain("Обращений пока нет");
  });
});

describe("кабинет: «Саппорт»", () => {
  it("только числа: открыто, отвечено, закрыто и всего", () => {
    mount(<SupportOwner />);
    const t = el.textContent!;
    expect(t).toContain("Саппорт");
    expect(t).toMatch(/открыто\s*3/);
    expect(t).toMatch(/отвечено\s*2/);
    expect(t).toMatch(/закрыто\s*7/);
    expect(t).toContain("всего 12");
    expect(el.querySelector(".ui-stat.focus")).not.toBeNull();
    expect(t).toContain("Открыть тикеты");
    expect(t).toContain("Отвечать можно прямо в приложении или в закрытом чате поддержки");
    const links = [...el.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(links).toContain("/inbox?tab=tickets&status=open");
    expect(links).toContain("/inbox?tab=tickets&status=answered");
    expect(links).toContain("/inbox?tab=tickets&status=closed");
    expect(links).toContain("/inbox?tab=tickets");
  });
});
