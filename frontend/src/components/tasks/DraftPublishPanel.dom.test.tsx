// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { ToastProvider } from "@/components/ui";
import { setLang } from "@/i18n";
import type { TaskDetail } from "@/api/hooks";
import type { MeOut } from "@/api/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const publish = vi.hoisted(() => ({ mutateAsync: vi.fn(), isPending: false }));

vi.mock("@/api/hooks", () => ({
  usePublishTask: () => publish,
}));

import { DraftPublishPanel } from "./DraftPublishPanel";

const TASK: TaskDetail = {
  id: 7,
  title: "HaizyStudio",
  description: "d",
  task_type: "visit",
  target_url: "https://example.org",
  reward: "0.01",
  total_slots: 400,
  filled_slots: 0,
  status: "draft",
  min_level: 1,
  xp_reward: 5,
  creator_id: 2,
  publish_cost: "4.4",
};

const author = { id: 2, is_owner: false, is_admin: false } as MeOut;
const owner = { id: 1, is_owner: true, is_admin: true } as MeOut;

let root: Root;
let el: HTMLDivElement;

beforeEach(() => {
  setLang("ru");
  publish.mutateAsync.mockReset();
  publish.isPending = false;
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
});

async function mount(task: TaskDetail, me: MeOut) {
  await act(async () => {
    root.render(
      <ToastProvider>
        <DraftPublishPanel task={task} me={me} />
      </ToastProvider>,
    );
  });
}

describe("DraftPublishPanel", () => {
  it("автор видит кнопку с суммой с сервера", async () => {
    await mount(TASK, author);
    expect(el.textContent).toContain("Опубликовать — спишется 4.4 TON");
    expect(el.querySelector("[data-testid=draft-wait-pay]")).toBeNull();
  });

  it("владелец не автор видит плашку и не получает кнопку публикации", async () => {
    await mount(TASK, owner);
    expect(el.textContent).toContain("Черновик: задание одобрено, ждёт оплаты бюджета автором (4.4 TON)");
    expect(el.textContent).not.toContain("Опубликовать — спишется");
    expect(el.querySelector("[data-testid=draft-publish]")).toBeNull();
  });

  it("подтверждение публикует один раз и не даёт нажать повторно, пока идёт запрос", async () => {
    let resolve!: () => void;
    publish.mutateAsync.mockImplementation(
      () =>
        new Promise<void>((r) => {
          resolve = r;
        }),
    );
    await mount(TASK, author);
    const open = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Опубликовать — спишется"));
    await act(async () => {
      open!.click();
    });
    const confirm = [...document.querySelectorAll("button")].find((b) => b.textContent === "Опубликовать");
    await act(async () => {
      confirm!.click();
      confirm!.click();
    });
    expect(publish.mutateAsync).toHaveBeenCalledTimes(1);
    await act(async () => {
      resolve();
    });
  });

  it("ошибка нехватки баланса показывается игроку", async () => {
    publish.mutateAsync.mockRejectedValue(new Error("Недостаточно TON на балансе создателя задания: нужно 4.4 TON."));
    await mount(TASK, author);
    const open = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Опубликовать — спишется"));
    await act(async () => {
      open!.click();
    });
    const confirm = [...document.querySelectorAll("button")].find((b) => b.textContent === "Опубликовать");
    await act(async () => {
      confirm!.click();
    });
    expect(document.body.textContent).toContain("Недостаточно TON");
  });
});
