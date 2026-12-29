// @vitest-environment jsdom
/**
 * Днём в «Прогулке» свободные «Засветись тут» не должны соседствовать с SKY TRAM / ORBIT TEA.
 * Панели остаются в DOM и гаснут классом off (opacity).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const m = vi.hoisted(() => ({ board: null as unknown }));
vi.mock("@/api/hooks", () => ({
  useCityAds: () => ({ data: m.board, refetch: vi.fn(async () => ({})) }),
}));

import { CityAds } from "./CityDayAds";
import { CityAdSpots } from "./CityAdSpots";
import { cityWalk } from "@/lib/cityWalk";

const FREE = {
  day: "2026-12-29",
  palette: {},
  spots: [
    { key: "banner_sky", format: "banner", title: "Голо-баннер", on_sale: true, price_day: "0.5", ad: null },
    { key: "banner_street", format: "banner", title: "Баннер", on_sale: true, price_day: "0.5", ad: null },
    { key: "neon_left", format: "neon", title: "Неон", on_sale: true, price_day: "0.3", ad: null },
    { key: "neon_right", format: "neon", title: "Неон", on_sale: true, price_day: "0.3", ad: null },
  ],
};

let root: Root;
let el: HTMLDivElement;

const render = () =>
  act(() =>
    root.render(
      <MemoryRouter>
        <CityAds />
        <CityAdSpots phase="day" />
      </MemoryRouter>,
    ),
  );

beforeEach(() => {
  m.board = FREE;
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => cityWalk.exit());
  act(() => root.unmount());
  el.remove();
});

describe("CityAds в «Прогулке»", () => {
  it("вне «Прогулки» свободные места пустые, обе панели на месте", () => {
    render();
    const ads = [...el.querySelectorAll(".ad")];
    expect(ads).toHaveLength(2);
    expect(ads.every((n) => !n.classList.contains("off"))).toBe(true);
    expect(el.querySelector(".cad-free")).toBeNull();
    expect(el.textContent).toContain("SKY TRAM");
    expect(el.textContent).toContain("ORBIT TEA");
  });

  it("в «Прогулке» панели гаснут, свободные места остаются", () => {
    render();
    act(() => cityWalk.enter());
    const ads = [...el.querySelectorAll(".ad")];
    expect(ads).toHaveLength(2);
    expect(ads.every((n) => n.classList.contains("off"))).toBe(true);
    expect(el.querySelector('[data-free="banner_sky"]')).not.toBeNull();
    expect(el.querySelector('[data-free="banner_street"]')).not.toBeNull();
  });

  it("после выхода из «Прогулки» панели снова видны", () => {
    render();
    act(() => cityWalk.enter());
    act(() => cityWalk.exit());
    expect([...el.querySelectorAll(".ad")].every((n) => !n.classList.contains("off"))).toBe(true);
  });
});
