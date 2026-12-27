// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { setLang } from "@/i18n";
import { CityPauseStub } from "./CityPauseStub";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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
  setLang("ru");
});

describe("заглушка паузы города", () => {
  it("по-русски показывает статус, причину и кнопку проверки", async () => {
    setLang("ru");
    const onCheck = vi.fn();
    await act(async () => {
      root.render(<CityPauseStub reason="техработы" onCheck={onCheck} />);
    });
    expect(el.textContent).toContain("Город на паузе");
    expect(el.textContent).toContain("техработы");
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent?.includes("Проверить снова"));
    expect(btn).toBeTruthy();
    await act(async () => {
      btn!.click();
    });
    expect(onCheck).toHaveBeenCalledTimes(1);
  });

  it("по-английски без причины не рисует блок сообщения", async () => {
    setLang("en");
    await act(async () => {
      root.render(<CityPauseStub onCheck={() => undefined} />);
    });
    expect(el.textContent).toContain("City on pause");
    expect(el.textContent).toContain("Check again");
    expect(el.textContent).not.toContain("Message from the team");
  });
});
