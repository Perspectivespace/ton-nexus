// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { setLang } from "@/i18n";
import { AppHeader } from "@/components/Brand";
import { FestiveGreet } from "./FestiveGreet";
import { festiveLampCount, FestiveGarland } from "./FestiveGarland";
import { FestiveGarlandLayer, FestiveSnowLayer } from "./FestiveLayer";
import { FestiveSnow } from "./FestiveSnow";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let el: HTMLDivElement;
const href = window.location.href;

function mockMotion(reduced: boolean) {
  window.matchMedia = ((q: string) =>
    ({
      matches: reduced && q.includes("prefers-reduced-motion"),
      media: q,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
      dispatchEvent() {
        return false;
      },
      onchange: null,
    })) as typeof window.matchMedia;
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.classList.remove("low-end");
  mockMotion(false);
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  setLang("ru");
});

afterEach(() => {
  act(() => root.unmount());
  el.remove();
  window.history.replaceState({}, "", href);
  document.documentElement.classList.remove("low-end");
  setLang("ru");
});

describe("праздничное оформление", () => {
  it("вне сезона гирлянда, снег, шапочка и плашка не рисуются", async () => {
    window.history.replaceState({}, "", "/?festive=2026-12-23");
    await act(async () => {
      root.render(
        <>
          <FestiveSnowLayer />
          <AppHeader />
          <FestiveGarlandLayer />
          <FestiveGreet />
        </>,
      );
    });
    expect(el.querySelector(".fest-snow")).toBeNull();
    expect(el.querySelector(".fest-garland")).toBeNull();
    expect(el.querySelector(".fest-hat")).toBeNull();
    expect(el.querySelector(".fest-greet")).toBeNull();
  });

  it("в сезон рисует гирлянду, шапочку и плашку", async () => {
    window.history.replaceState({}, "", "/?festive=2026-12-24");
    await act(async () => {
      root.render(
        <>
          <FestiveSnowLayer />
          <AppHeader />
          <FestiveGarlandLayer />
          <FestiveGreet />
        </>,
      );
    });
    expect(el.querySelector(".fest-garland")).toBeTruthy();
    expect(el.querySelector(".fest-hat")).toBeTruthy();
    expect(el.textContent).toContain("С Новым годом!");
    expect(el.querySelector(".fest-snow")).toBeTruthy();
  });

  it("при prefers-reduced-motion снега нет", async () => {
    mockMotion(true);
    await act(async () => {
      root.render(<FestiveSnow />);
    });
    expect(el.querySelector(".fest-snow")).toBeNull();
  });

  it("закрытие плашки запоминается", async () => {
    window.history.replaceState({}, "", "/?festive=2026-12-30");
    await act(async () => {
      root.render(<FestiveGreet />);
    });
    const btn = el.querySelector(".fest-greet-x") as HTMLButtonElement;
    expect(btn).toBeTruthy();
    expect(btn.getBoundingClientRect).toBeTruthy();
    await act(async () => {
      btn.click();
    });
    expect(el.querySelector(".fest-greet")).toBeNull();
    expect(localStorage.getItem("nn-festive-greet")).toBe("2026");
    await act(async () => {
      root.render(<FestiveGreet />);
    });
    expect(el.querySelector(".fest-greet")).toBeNull();
  });

  it("число ламп: 10 на 360 px, 11 на 390", () => {
    expect(festiveLampCount(360)).toBe(10);
    expect(festiveLampCount(390)).toBe(11);
  });

  it("гирлянда рисует лампы, ореолы radialGradient и 3 группы мерцания", async () => {
    await act(async () => {
      root.render(<FestiveGarland />);
    });
    const svg = el.querySelector(".fest-garland svg");
    expect(svg).toBeTruthy();
    expect(svg?.querySelectorAll("radialGradient").length).toBeGreaterThanOrEqual(8);
    expect(el.querySelectorAll(".fest-breathe")).toHaveLength(3);
    expect(el.querySelectorAll(".fest-breathe ellipse").length / 2).toBe(10);
    expect(svg?.innerHTML ?? "").not.toMatch(/filter/i);
  });
});
