// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { GuideFacts } from "@/lib/ownerGuide";
import { OWNER_TOUR_KEY } from "@/lib/ownerTour";
import { OwnerTour, ownerTourSlides } from "./OwnerTour";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const facts: GuideFacts = {
  deposit: { enabled: false, min_ton: "0.1" },
  payout: { enabled: false },
  withdraw: {
    min_ton: "0.2", max_per_request_ton: "50", daily_per_user_ton: "20", cooldown_hours: 24,
    linked_wallet_only: true, review_threshold_ton: "10", mode: "manual", alerts_enabled: true, alert_threshold_ton: "10",
  },
  miner: { ton_per_hour: "0.00013889" },
  daily: Object.fromEntries([1, 2, 3, 4, 5, 6, 7].map((d) => [`day_${d}`, { ton: "0.001", xp: 1, focus: 0 }])),
};

const meState = vi.hoisted(() => ({
  data: null as Record<string, unknown> | null,
  isLoading: false,
  isError: false,
}));
const saveMutate = vi.hoisted(() => vi.fn());

vi.mock("@/api/hooks", async (orig) => ({
  ...(await orig<typeof import("@/api/hooks")>()),
  useMe: () => meState,
  useOnboardingSave: () => ({ mutate: saveMutate, isPending: false }),
}));

import { OwnerGuide } from "@/pages/OwnerGuide";

const ownerMe = {
  id: 1, telegram_id: 1, username: "o", first_name: "Владелец",
  is_owner: true, is_admin: false, is_ambassador: false, can_deploy: false,
  onboarding: { intro_done: true, hints: [], owner_tour_done: false },
};
const adminMe = { ...ownerMe, is_owner: false, is_admin: true, first_name: "Админ" };
const playerMe = { ...ownerMe, is_owner: false, is_admin: false, first_name: "Игрок" };

let root: Root | null = null;
let host: HTMLDivElement;

function mount(el: React.ReactNode, path = "/owner-guide") {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  act(() =>
    root!.render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[path]}>{el}</MemoryRouter>
      </QueryClientProvider>,
    ),
  );
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

async function waitFor(pred: () => boolean, ms = 1500) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (pred()) return;
    await flush();
    await new Promise((r) => setTimeout(r, 20));
  }
  throw new Error("waitFor timeout: " + (host?.textContent ?? "").slice(0, 200));
}

beforeEach(() => {
  localStorage.clear();
  saveMutate.mockReset();
  meState.data = ownerMe;
  meState.isLoading = false;
  meState.isError = false;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo) => {
    const url = String(input);
    if (url.includes("/api/v1/owner-guide")) {
      return new Response(JSON.stringify(facts), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});

afterEach(() => {
  act(() => root?.unmount());
  root = null;
  host?.remove();
  vi.unstubAllGlobals();
});

describe("OwnerTour экран", () => {
  it("четыре экрана владельца, Далее, точки, Пропустить, Готово, Escape", () => {
    const onDone = vi.fn();
    mount(<OwnerTour variant="owner" facts={facts} onDone={onDone} />);
    const dlg = host.querySelector("[role=dialog]")!;
    expect(dlg.getAttribute("aria-modal")).toBe("true");
    expect(host.textContent).toContain("Гид и живые цифры");
    expect(host.textContent).toContain("0,2");
    expect(host.querySelectorAll("[role=tab]").length).toBe(4);

    const next = [...host.querySelectorAll("button")].find((b) => b.textContent === "Далее")!;
    act(() => next.click());
    expect(host.textContent).toContain("Настройки и гид");
    act(() => next.click());
    expect(host.textContent).toContain("Касса и вывод");
    expect(host.textContent).toContain("от 10 TON");
    act(() => next.click());
    expect(host.textContent).toContain("Роли и Управление");
    const done = [...host.querySelectorAll("button")].find((b) => b.textContent === "Готово")!;
    act(() => done.click());
    expect(onDone).toHaveBeenCalledTimes(1);

    act(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })));
    expect(onDone).toHaveBeenCalledTimes(2);

    const skip = [...host.querySelectorAll("button")].find((b) => b.textContent === "Пропустить")!;
    act(() => skip.click());
    expect(onDone).toHaveBeenCalledTimes(3);
  });

  it("свайп больше 48 px листает экран", () => {
    mount(<OwnerTour variant="owner" facts={facts} onDone={() => {}} />);
    const dlg = host.querySelector("[role=dialog]") as HTMLElement;
    const pointer = (type: string, x: number) => {
      const e = new Event(type, { bubbles: true });
      Object.defineProperty(e, "clientX", { value: x });
      return e;
    };
    act(() => {
      dlg.dispatchEvent(pointer("pointerdown", 200));
      dlg.dispatchEvent(pointer("pointerup", 140));
    });
    expect(host.textContent).toContain("Настройки и гид");
  });

  it("версия админа говорит про сдачи, задания и закрытый кабинет", () => {
    const slides = ownerTourSlides("admin", facts);
    expect(slides).toHaveLength(4);
    const all = slides.map((s) => s.title + " " + s.text).join(" ");
    expect(all).toContain("Модерации");
    expect(all).toContain("Переход");
    expect(all).toContain("Кампанию");
    expect(all).toContain("Касса открыта админу");
    expect(all).toContain("Кабинет владельца");
    expect(all).not.toContain("Админов назначает владелец");
    mount(<OwnerTour variant="admin" facts={facts} onDone={() => {}} />);
    expect(host.querySelector("[data-variant=admin]")).not.toBeNull();
    expect(host.textContent).toContain("Гид для админа");
  });
});

describe("экскурсия на /owner-guide", () => {
  it("показ при первом входе владельца", async () => {
    mount(<OwnerGuide />);
    await waitFor(() => !!host.querySelector("[role=dialog]"));
    expect(host.textContent).toContain("Гид и живые цифры");
    expect(host.textContent).toContain("Пройти экскурсию заново");
  });

  it("пропуск закрывает экскурсию и пишет отметку", async () => {
    mount(<OwnerGuide />);
    await waitFor(() => !!host.querySelector("[role=dialog]"));
    const skip = [...host.querySelectorAll("button")].find((b) => b.textContent === "Пропустить")!;
    act(() => skip.click());
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(localStorage.getItem(OWNER_TOUR_KEY)).toBe("1");
    expect(saveMutate).toHaveBeenCalledWith({ owner_tour_done: true });
  });

  it("повтор по кнопке открывает экскурсию снова", async () => {
    meState.data = { ...ownerMe, onboarding: { intro_done: true, hints: [], owner_tour_done: true } };
    localStorage.setItem(OWNER_TOUR_KEY, "1");
    mount(<OwnerGuide />);
    await waitFor(() => host.textContent?.includes("Пройти экскурсию заново") ?? false);
    expect(host.querySelector("[role=dialog]")).toBeNull();
    const replay = [...host.querySelectorAll("button")].find((b) => b.textContent === "Пройти экскурсию заново")!;
    act(() => replay.click());
    await waitFor(() => !!host.querySelector("[role=dialog]"));
    expect(host.textContent).toContain("Гид и живые цифры");
  });

  it("якорь #card- не показывает экскурсию", async () => {
    mount(<OwnerGuide />, "/owner-guide#card-miner_base_rate");
    await waitFor(() => host.textContent?.includes("Гид владельца") ?? false);
    await flush();
    expect(host.querySelector("[role=dialog]")).toBeNull();
  });

  it("без прав экскурсии нет", async () => {
    meState.data = playerMe;
    mount(<OwnerGuide />);
    await waitFor(() => host.textContent?.includes("Нет доступа") ?? false);
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(host.textContent).not.toContain("Пройти экскурсию заново");
  });

  it("админу показывают отдельную версию", async () => {
    meState.data = adminMe;
    mount(<OwnerGuide />);
    await waitFor(() => !!host.querySelector("[role=dialog]"));
    expect(host.querySelector("[data-variant=admin]")).not.toBeNull();
    expect(host.textContent).toContain("Гид для админа");
    expect(host.textContent).not.toContain("Гид и живые цифры");
  });
});
