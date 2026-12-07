// @vitest-environment jsdom
/**
 * Экран района (PR 2 районов): доступ только dev/владельцу, вход в центре, 4 слоя со своей скоростью,
 * подкраска рассвета/вечера, на слабом устройстве — одна сведённая картинка без уличных событий; выход — на главную.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const m = vi.hoisted(() => ({
  me: { data: { is_owner: true } as { is_owner: boolean } | undefined, isLoading: false },
  load: vi.fn(),
  life: vi.fn(() => ({ stop: vi.fn(), spawn: vi.fn() })),
  phase: "night" as "dawn" | "day" | "dusk" | "night",
  event: vi.fn(),
  signal: undefined as { code: string | null } | undefined,
  ads: { data: undefined } as {
    data?: {
      day?: string;
      spots: {
        key: string;
        price_day: string | null;
        on_sale?: boolean;
        format?: string;
        ad: { id: number; title: string; subtitle: string | null; color: string; body?: string | null; link_url?: string | null; link_kind?: string | null; until?: string; image_url?: string | null } | null;
      }[];
      prices?: Record<string, string>;
    };
  },
  lobby: {
    data: undefined as
      | {
          types: { type: string; seats: number; board: number; stake_nano: string; prizes_nano: string[]; pot_nano: string; commission_bps: number; waiting: number }[];
          active_room_id: number | null;
          server_time: string;
        }
      | undefined,
    isError: false,
  },
}));
vi.mock("@/api/hooks", () => ({ useMe: () => m.me, useDistrictAds: () => m.ads, sendCityAdEvent: m.event, useCitySignal: () => ({ data: m.signal }) }));
vi.mock("@/lib/arena/hooks", () => ({ useArenaLobby: () => m.lobby }));
vi.mock("@/lib/districtAssets", () => ({ loadDistrict: m.load, preloadWhenIdle: () => () => {} }));
vi.mock("@/lib/districtLife", () => ({ startDistrictLife: m.life }));
vi.mock("@/lib/cityPhase", () => ({ useCityPhase: () => ({ phase: m.phase, upcoming: null }) }));

import { District } from "./District";
import { cityWalk } from "@/lib/cityWalk";
import { districtNav } from "@/lib/districtNav";
import { restX } from "@/lib/districts";

let root: Root;
let el: HTMLDivElement;
let path = "";
let search = "";
function Where() {
  const loc = useLocation();
  path = loc.pathname;
  search = loc.search;
  return null;
}
const render = async (url: string) => {
  await act(async () =>
    root.render(
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/district" element={<District />} />
          <Route path="*" element={<p>home</p>} />
        </Routes>
        <Where />
      </MemoryRouter>,
    ),
  );
  await act(async () => {
    await Promise.resolve();
  });
};

beforeEach(() => {
  m.me = { data: { is_owner: true }, isLoading: false };
  m.phase = "night";
  m.signal = undefined;
  m.lobby = {
    data: {
      types: [{ type: "a4", seats: 4, board: 9, stake_nano: "100000000", prizes_nano: ["360000000"], pot_nano: "400000000", commission_bps: 1000, waiting: 0 }],
      active_room_id: null,
      server_time: "2026-11-27T12:00:00Z",
    },
    isError: false,
  };
  m.ads = {
    data: {
      spots: [
        { key: "rows_facade", price_day: "1.50", ad: null },
        { key: "rows_line", price_day: "0.5", ad: null },
        { key: "rows_neon", price_day: "0.7", ad: null },
        { key: "rows_banner", price_day: "1", ad: null },
      ],
    },
  };
  m.load.mockImplementation(async (_d: string, art: string, lite: boolean) =>
    lite ? { flat: `/flat-${art}.webp` } : { sky: `/sky-${art}`, far: `/far-${art}`, mid: `/mid-${art}`, near: `/near-${art}` },
  );
  m.life.mockClear();
  districtNav.reset();
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", () => {});
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
});
afterEach(() => {
  act(() => root.unmount());
  el.remove();
  document.documentElement.classList.remove("low-end");
  vi.unstubAllGlobals();
});

describe("district screen", () => {
  it("secret code: shown in the street layer only while the server returns it; static on low-end", async () => {
    await render("/district?d=port");
    expect(el.querySelector(".ss-holo")).toBeNull();
    act(() => root.unmount());
    root = createRoot(el);
    m.signal = { code: "NEON-42" };
    await render("/district?d=port");
    const holo = el.querySelector<HTMLElement>(".ss-holo")!;
    expect(holo.closest(".dz-mid")).not.toBeNull(); // едет вместе с улицей, не в интерфейсе
    expect(holo.closest(".dz-ui")).toBeNull();
    expect(holo.textContent).toContain("NEON-42");
    expect(holo.dataset.place).toBe("port");
    expect(holo.classList.contains("still")).toBe(false);
    act(() => root.unmount());
    root = createRoot(el);
    document.documentElement.classList.add("low-end");
    await render("/district?d=rows");
    expect(el.querySelector(".dz-flat .ss-holo")?.classList.contains("still")).toBe(true);
  });

  it("final art (Неон-ряды, Порт, Арена) shows no «Черновик» badge", async () => {
    await render("/district?d=rows");
    expect(el.querySelector(".dz-badge")).toBeNull();
    expect(el.querySelector(".dz-far img")?.getAttribute("src")).toBe("/far-night");
    act(() => root.unmount());
    root = createRoot(el);
    await render("/district?d=port");
    expect(el.querySelector(".dz-badge")).toBeNull();
    expect(el.querySelector(".dz-far img")?.getAttribute("src")).toBe("/far-night");
    act(() => root.unmount());
    root = createRoot(el);
    await render("/district?d=arena");
    expect(el.querySelector(".dz-badge")).toBeNull();
    expect(el.querySelector(".dz-far img")?.getAttribute("src")).toBe("/far-night");
  });

  it("rows: near moves with the street, the walker layer is above the stall", async () => {
    await render("/district?d=rows");
    const layers = [...el.querySelectorAll<HTMLElement>(".dz-layer")];
    expect(layers.map((l) => [l.className, l.dataset.k])).toEqual([
      ["dz-layer dz-sky", "0.25"],
      ["dz-layer dz-far", "0.55"],
      ["dz-layer dz-mid", "1"],
      ["dz-layer dz-near", "1"],
      ["dz-layer dz-front", "1"],
    ]);
    const near = el.querySelector(".dz-near")!;
    const front = el.querySelector(".dz-front")!;
    expect(near.compareDocumentPosition(front) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(m.life).toHaveBeenCalledWith(el.querySelector(".dz-mid"), expect.any(Array), {
      front: { el: front, kinds: ["walker"] },
    });
  });

  it("renders 4 layers at their speeds, entered at the centre, and hides the app chrome", async () => {
    await render("/district?d=port");
    const layers = [...el.querySelectorAll<HTMLElement>(".dz-layer")];
    expect(layers.map((l) => [l.className, l.dataset.k])).toEqual([
      ["dz-layer dz-sky", "0.25"],
      ["dz-layer dz-far", "0.55"],
      ["dz-layer dz-mid", "1"],
      ["dz-layer dz-near", "1.3"],
    ]);
    expect(layers.map((l) => l.style.transform)).toEqual(Array(4).fill("translate3d(0.00px,0,0)"));
    expect(m.load).toHaveBeenCalledWith("port", "night", false);
    expect(el.querySelector(".dz")?.getAttribute("data-tint")).toBeNull();
    expect(document.documentElement.classList.contains("district-open")).toBe(true);
    expect(m.life).toHaveBeenCalledTimes(1);
    expect(el.querySelector(".dz")?.getAttribute("aria-label")).toContain("Порт");
    expect(el.querySelector(".dz-strip [aria-current=page]")?.textContent).toBe("Порт");
  });

  it("dawn = day art + tint, dusk = night art + tint", async () => {
    m.phase = "dawn";
    await render("/district?d=rows");
    expect(m.load).toHaveBeenLastCalledWith("rows", "day", false);
    expect(el.querySelector(".dz-tint.dawn")).not.toBeNull();
    act(() => root.unmount());
    root = createRoot(el);
    m.phase = "dusk";
    await render("/district?d=rows");
    expect(m.load).toHaveBeenLastCalledWith("rows", "night", false);
    expect(el.querySelector(".dz-tint.dusk")).not.toBeNull();
  });

  it("low-end: one flattened image, no street events", async () => {
    document.documentElement.classList.add("low-end");
    await render("/district?d=rows");
    const layers = [...el.querySelectorAll<HTMLElement>(".dz-layer")];
    expect(layers.map((l) => l.className)).toEqual(["dz-layer dz-flat"]);
    expect(layers[0].querySelector("img")?.getAttribute("src")).toBe("/flat-night.webp");
    expect(m.life).not.toHaveBeenCalled();
  });

  it("?lite=1 shows the low-end variant", async () => {
    await render("/district?d=rows&lite=1");
    expect(el.querySelectorAll(".dz-layer").length).toBe(1);
  });

  it("exit returns home and restores the chrome", async () => {
    await render("/district?d=rows");
    await act(async () => el.querySelector<HTMLButtonElement>(".walk-exit")!.click());
    expect(path).toBe("/");
    expect(document.documentElement.classList.contains("district-open")).toBe(false);
  });

  it("production: open to every player (not only the owner), both districts; promo stays non-interactive", async () => {
    vi.stubEnv("DEV", false);
    try {
      for (const d of ["rows", "port", "arena"]) {
        m.me = { data: { is_owner: false }, isLoading: false };
        await render(`/district?d=${d}`);
        expect(path).toBe("/district");
        expect(el.querySelector(".dz")?.getAttribute("data-district")).toBe(d);
        expect(el.querySelectorAll(".dz-idles button, .dz-idles a").length).toBe(0); // покупка в районах — PR 6
        act(() => root.unmount());
        root = createRoot(el);
      }
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("strip: Порт → Неон-ряды and Центр (walk mode on the main page); edges show the neighbours", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true })); // «меньше движения» — переход сразу
    await render("/district?d=port");
    expect(el.querySelector(".dz-edge.l")?.textContent).toContain("Неон-ряды");
    expect(el.querySelector(".dz-edge.r")?.textContent).toContain("Арена");
    const btn = (t: string) => [...el.querySelectorAll<HTMLButtonElement>(".dz-strip button")].find((b) => b.textContent === t)!;
    await act(async () => btn("Неон-ряды").click());
    expect(path).toBe("/district");
    await act(async () => {
      await Promise.resolve();
    });
    expect(el.querySelector(".dz-strip [aria-current=page]")?.textContent).toBe("Неон-ряды");
    expect(districtNav.takeArrival()).toBeNull(); // новая сцена забрала направление прихода для камеры
    await act(async () => btn("Центр").click());
    expect(path).toBe("/");
    expect(cityWalk.get().active).toBe(true);
    act(() => cityWalk.exit());
  });

  it("«Выйти» — на главную без «Прогулки»", async () => {
    await render("/district?d=rows");
    await act(async () => el.querySelector<HTMLButtonElement>(".walk-exit")!.click());
    expect(path).toBe("/");
    expect(cityWalk.get().active).toBe(false);
  });

  it("arena: four webp layers, no draft badge, four ad spots, no secret promo", async () => {
    m.load.mockClear();
    m.life.mockClear();
    m.signal = { code: "NEON-42" };
    m.ads = {
      data: {
        spots: [
          { key: "arena_facade", price_day: "1.5", on_sale: true, ad: null },
          { key: "arena_line", price_day: "1", on_sale: true, ad: null },
          { key: "arena_neon", price_day: "0.3", on_sale: true, ad: null },
          { key: "arena_banner", price_day: "0.5", on_sale: true, ad: null },
        ],
      },
    };
    await render("/district?d=arena");
    expect(m.load).toHaveBeenCalledWith("arena", "night", false);
    expect(m.life).toHaveBeenCalledTimes(1);
    const layers = [...el.querySelectorAll<HTMLElement>(".dz-layer")];
    expect(layers.map((l) => [l.className, l.dataset.k])).toEqual([
      ["dz-layer dz-sky", "0.25"],
      ["dz-layer dz-far", "0.55"],
      ["dz-layer dz-mid", "1"],
      ["dz-layer dz-near", "1.3"],
    ]);
    expect(el.querySelector(".dz-far img")?.getAttribute("src")).toBe("/far-night");
    expect(el.querySelector(".dz-head")).toBeNull();
    expect(el.querySelector(".dz-badge")).toBeNull();
    expect(el.querySelector(".dz-strip [aria-current=page]")?.textContent).toBe("Арена");
    expect(el.querySelector(".dz-edge.l")?.textContent).toContain("Порт");
    expect(el.querySelector(".dz-edge.r")).toBeNull();
    expect(el.querySelector(".ss-holo")).toBeNull();
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-idle")];
    expect(idle.map((n) => n.dataset.spot)).toEqual(["arena_facade", "arena_line", "arena_neon", "arena_banner"]);
    expect(idle[0].classList.contains("dz-poster")).toBe(true);
    expect(idle[0].querySelector(".t")?.textContent).toBe("Арена ждёт бойцов");
    expect([...el.querySelectorAll<HTMLElement>(".dz-mid .dz-hit")].map((n) => [n.dataset.spot, n.dataset.kind])).toEqual([
      ["arena_facade", "poster"],
      ["arena_line", "buy"],
      ["arena_neon", "buy"],
      ["arena_banner", "buy"],
      ["arena_gate", "enter"],
    ]);
    expect(el.querySelector(".az-gate-plate")?.textContent).toBe("Вход");
  });

  it("arena lite: one flat picture, no street events", async () => {
    m.life.mockClear();
    await render("/district?d=arena&lite=1");
    expect([...el.querySelectorAll(".dz-layer")].map((l) => l.className)).toEqual(["dz-layer dz-flat"]);
    expect(el.querySelector(".dz-flat img")?.getAttribute("src")).toBe("/flat-night.webp");
    expect(el.querySelector(".dz-badge")).toBeNull();
    expect(m.life).not.toHaveBeenCalled();
  });

  it("unknown district falls back to Неон-ряды", async () => {
    await render("/district?d=moon");
    expect(m.load).toHaveBeenLastCalledWith("rows", "night", false);
  });
});

describe("district: idle promo on free ad spots (Неон-ряды)", () => {
  it("all four free surfaces advertise themselves inside the street layer, with the price; no tap handling", async () => {
    await render("/district?d=rows");
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-idle")];
    expect(idle.map((n) => n.dataset.spot)).toEqual(["rows_facade", "rows_line", "rows_neon", "rows_banner"]);
    const facade = idle[0];
    expect(facade.querySelector(".t")?.textContent).toBe("Место для рекламы");
    expect(facade.querySelector(".p")?.textContent).toBe("от 1,5 TON/сутки");
    expect(idle[1].textContent).toBe("Место для рекламы · от 0,5 TON/сутки");
    expect(idle[2].textContent).toBe("Засветись тут");
    expect(idle[3].textContent).toBe("Засветись тут");
    expect(el.querySelector(".dz-idles")?.getAttribute("aria-hidden")).toBe("true");
    expect(el.querySelectorAll(".dz-idles button, .dz-idles a").length).toBe(0);
  });

  it("no spot row yet — the type price is used", async () => {
    m.ads = { data: { spots: [], prices: { facade_screen: "1.5", line: "1" } } };
    await render("/district?d=rows");
    expect(el.querySelector(".k-facade_screen .p")?.textContent).toBe("от 1,5 TON/сутки");
    expect(el.querySelector(".k-line")?.textContent).toBe("Место для рекламы · от 1 TON/сутки");
  });

  it("a bought spot shows the buyer's ad in the same look (PR 6): title, caption, colour — no promo", async () => {
    m.ads.data!.spots[0].ad = { id: 1, title: "PIXEL CAFE", subtitle: "второй кофе в подарок", color: "mint" };
    m.ads.data!.spots[3].ad = { id: 2, title: "NEXUS", subtitle: "скидка 20 %", color: "magenta" };
    m.ads.data!.spots[1].ad = { id: 3, title: "БЕГУЩАЯ СТРОКА РЫНКА", subtitle: null, color: "amber" };
    await render("/district?d=rows");
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-idle")];
    expect(idle.map((n) => n.dataset.spot)).toEqual(["rows_facade", "rows_line", "rows_neon", "rows_banner"]);
    const [facade, line, neon, banner] = idle;
    expect(facade.classList.contains("dz-ad")).toBe(true);
    expect(facade.querySelector(".tag")).toBeNull();
    expect(facade.querySelector(".t")?.textContent).toBe("PIXEL CAFE");
    expect(facade.querySelector(".p")?.textContent).toBe("второй кофе в подарок");
    expect(facade.style.getPropertyValue("--ac")).toBe("#5DFFB0");
    expect(line.classList.contains("dz-ad")).toBe(true);
    expect(line.textContent).toBe("БЕГУЩАЯ СТРОКА РЫНКА");
    expect(banner.querySelector(".t")?.textContent).toBe("NEXUS");
    expect(banner.querySelector(".s")?.textContent).toBe("скидка 20 %");
    expect(banner.style.getPropertyValue("--ac")).toBe("#FF2E7E");
    // свободное место по-прежнему рекламирует само себя
    expect(neon.classList.contains("dz-ad")).toBe(false);
    expect(neon.textContent).toBe("Засветись тут");
  });

  it("Порт: the 4 free spots show promo; the crane-boom ticker is tilted along the boom", async () => {
    m.ads = { data: { spots: [], prices: { line: "1", banner: "0.5", neon: "0.3" } } };
    await render("/district?d=port");
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-idle")];
    expect(idle.map((n) => n.dataset.spot)).toEqual(["port_line", "port_banner_cargo", "port_banner_tram", "port_neon"]);
    expect(idle.map((n) => n.className.split(" ")[1])).toEqual(["k-line", "k-banner", "k-banner", "k-neon"]);
    expect(idle[0].style.transform).toBe("rotate(16deg)");
    expect(idle[1].style.transform).toBe("");
    expect(idle[0].textContent).toBe("Место для рекламы · от 1 TON/сутки");
  });

  it("Арена: facade is the event poster, the other 3 free spots still show promo", async () => {
    m.ads = { data: { spots: [], prices: { facade_screen: "1.5", line: "1", banner: "0.5", neon: "0.3" } } };
    await render("/district?d=arena");
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-idle")];
    expect(idle.map((n) => n.dataset.spot)).toEqual(["arena_facade", "arena_line", "arena_neon", "arena_banner"]);
    expect(idle.map((n) => n.className.split(" ")[1])).toEqual(["k-facade_screen", "k-line", "k-neon", "k-banner"]);
    expect(idle.every((n) => n.style.transform === "")).toBe(true);
    expect(idle[0].classList.contains("dz-poster")).toBe(true);
    expect(idle[0].querySelector(".tag")?.textContent).toBe("Арена");
    expect(idle[0].querySelector(".t")?.textContent).toBe("Арена ждёт бойцов");
    expect(idle[0].querySelector(".p")?.textContent).toBe("от 0.1 TON");
    expect(idle[1].textContent).toBe("Место для рекламы · от 1 TON/сутки");
    expect(idle[2].textContent).toBe("Засветись тут");
    expect(idle[3].textContent).toBe("Засветись тут");
    expect(el.querySelector(".ss-holo")).toBeNull();
    expect(el.querySelector(".az-gate-k")?.textContent).toBe("Вход");
  });

  it("low-end: promo stays on the flattened image, still (first slogan, no rotation)", async () => {
    document.documentElement.classList.add("low-end");
    await render("/district?d=rows");
    const idle = [...el.querySelectorAll<HTMLElement>(".dz-flat .dz-idle")];
    expect(idle.length).toBe(4);
    expect(idle.every((n) => n.classList.contains("still"))).toBe(true);
    expect(idle[1].textContent).toBe("Место для рекламы");
  });
});

describe("district: taps on ad spots (PR 6b)", () => {
  const ptr = (type: string, x: number, y: number, target: EventTarget) => {
    const e = new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true });
    Object.assign(e, { pointerId: 1, isPrimary: true });
    target.dispatchEvent(e);
  };
  const hit = (spot: string) => el.querySelector<HTMLElement>(`.dz-hit[data-spot="${spot}"]`)!;
  const tap = async (t: HTMLElement, dx = 3, dy = 2) =>
    act(async () => {
      ptr("pointerdown", 100, 300, t);
      ptr("pointermove", 100 + dx, 300 + dy, window);
      ptr("pointerup", 100 + dx, 300 + dy, window);
    });
  beforeEach(() => {
    m.event.mockClear();
    m.ads = {
      data: {
        day: "2026-11-10",
        spots: [
          {
            key: "rows_facade", format: "facade_screen", price_day: "1.5", on_sale: true,
            ad: { id: 11, title: "PIXEL CAFE", subtitle: "второй кофе в подарок", color: "mint", body: "Свежая обжарка", link_url: "https://t.me/pixel", link_kind: "telegram", until: "2026-11-12" },
          },
          { key: "rows_line", format: "line", price_day: "1", on_sale: false, ad: null },
          { key: "rows_neon", format: "neon", price_day: "0.3", on_sale: true, ad: null },
          { key: "rows_banner", format: "banner", price_day: "0.5", on_sale: true, ad: null },
        ],
      },
    };
  });

  it("hit areas over the spots in the street layer: bought → ad, free on sale → buy, off sale — none", async () => {
    await render("/district?d=rows");
    const hits = [...el.querySelectorAll<HTMLElement>(".dz-mid .dz-hits .dz-hit")];
    expect(hits.map((h) => [h.dataset.spot, h.dataset.kind])).toEqual([
      ["rows_facade", "ad"],
      ["rows_neon", "buy"],
      ["rows_banner", "buy"],
    ]);
    expect(hits[0].getAttribute("role")).toBe("button");
    expect(hits[0].getAttribute("aria-label")).toBe("Реклама: PIXEL CAFE, второй кофе в подарок");
    expect(hits[1].getAttribute("aria-label")).toContain("Свободное место");
    expect(hits[0].style.left).toBe("42.3%");
  });

  it("facade screen with an approved image: the image fills the screen, the caption sits on the plate", async () => {
    m.ads.data!.spots[0].ad!.image_url = "/api/v1/city-ads/images/0123456789abcdef0123456789abcdef.webp";
    await render("/district?d=rows");
    const scr = el.querySelector<HTMLElement>('.dz-idle.dz-ad.k-facade_screen[data-spot="rows_facade"]')!;
    expect(scr.classList.contains("has-pic")).toBe(true);
    expect(scr.querySelector("img.pic")!.getAttribute("src")).toMatch(/\/api\/v1\/city-ads\/images\/[0-9a-f]{32}\.webp$/);
    expect(scr.querySelector(".cap .t")!.textContent).toBe("PIXEL CAFE");
    // остальные места — без картинок
    expect(el.querySelectorAll(".dz-idle img").length).toBe(1);
  });

  it("an impression is counted once the street is on screen", async () => {
    await render("/district?d=rows");
    expect(m.event).toHaveBeenCalledWith(11, "impression", "2026-11-10");
    expect(m.event).toHaveBeenCalledTimes(1);
  });

  it("tapping a bought spot opens the ad card with its link; open is counted; «Закрыть» and Back close it", async () => {
    await render("/district?d=rows");
    await tap(hit("rows_facade"));
    const card = el.querySelector(".cad-card")!;
    expect(card).not.toBeNull();
    expect(card.querySelector(".cc-title")?.textContent).toBe("PIXEL CAFE");
    expect(card.querySelector(".cc-kicker")?.textContent).toContain("ЭКРАН НА ФАСАДЕ");
    expect(card.querySelector(".cc-link")?.textContent).toContain("t.me");
    expect(m.event).toHaveBeenCalledWith(11, "open", "2026-11-10");
    expect(hit("rows_facade").getAttribute("aria-pressed")).toBe("true");
    expect(document.documentElement.classList.contains("city-walk-card")).toBe(true);
    // переход в Telegram — сразу, без подтверждения; считается
    const open = vi.fn();
    vi.stubGlobal("open", open);
    await act(async () => [...card.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "Перейти")!.click());
    expect(m.event).toHaveBeenCalledWith(11, "click", "2026-11-10");
    await act(async () => [...el.querySelectorAll<HTMLButtonElement>(".cad-card button")].find((b) => b.textContent === "Закрыть")!.click());
    expect(el.querySelector(".cad-card")).toBeNull();
    expect(document.documentElement.classList.contains("city-walk-card")).toBe(false);
  });

  it("tapping empty street closes the card; a swipe over a spot pans and opens nothing", async () => {
    await render("/district?d=rows");
    await tap(hit("rows_facade"));
    expect(el.querySelector(".cad-card")).not.toBeNull();
    await tap(el.querySelector<HTMLElement>(".dz-mid img")!);
    expect(el.querySelector(".cad-card")).toBeNull();
    await tap(hit("rows_facade"), 40, 0); // протяжка
    expect(el.querySelector(".cad-card")).toBeNull();
    await tap(hit("rows_neon"), 0, 30); // вертикальный смахивающий жест — тоже не касание
    expect(path).toBe("/district");
  });

  it("tapping a free spot opens buying of that spot in that district", async () => {
    await render("/district?d=rows");
    await tap(hit("rows_neon"));
    expect(path).toBe("/ads");
    expect(new URLSearchParams(search).get("district")).toBe("rows");
    expect(new URLSearchParams(search).get("spot")).toBe("rows_neon");
  });

  it("keyboard: Enter on a spot acts like a tap", async () => {
    await render("/district?d=rows");
    await act(async () => hit("rows_facade").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })));
    expect(el.querySelector(".cad-card .cc-title")?.textContent).toBe("PIXEL CAFE");
  });

  it("Порт: the tilted crane line is tappable too (rotated hit area)", async () => {
    m.ads = {
      data: {
        day: "2026-11-10",
        spots: [{ key: "port_line", format: "line", price_day: "1", on_sale: true, ad: { id: 21, title: "ДОСТАВКА ГРУЗОВ", subtitle: null, color: "cyan", until: "2026-11-10" } }],
      },
    };
    await render("/district?d=port");
    expect(hit("port_line").style.transform).toBe("rotate(16deg)");
    await tap(hit("port_line"));
    expect(el.querySelector(".cad-card .cc-title")?.textContent).toBe("ДОСТАВКА ГРУЗОВ");
    expect(el.querySelector(".cad-card .cc-link")).toBeNull();
  });

  it("Арена: tapping a free ring line opens buying of that spot in the Arena district", async () => {
    m.ads = {
      data: {
        day: "2026-11-10",
        spots: [
          { key: "arena_facade", format: "facade_screen", price_day: "1.5", on_sale: true, ad: { id: 31, title: "ARENA CUP", subtitle: "финал сезона", color: "violet", until: "2026-11-12" } },
          { key: "arena_line", format: "line", price_day: "1", on_sale: true, ad: null },
          { key: "arena_neon", format: "neon", price_day: "0.3", on_sale: true, ad: null },
          { key: "arena_banner", format: "banner", price_day: "0.5", on_sale: true, ad: null },
        ],
      },
    };
    await render("/district?d=arena");
    // даже если на фасаде ещё висит старое объявление — это афиша, не реклама и не покупка
    expect(hit("arena_facade").dataset.kind).toBe("poster");
    expect(el.querySelector('.dz-poster[data-spot="arena_facade"]')?.textContent).toContain("Арена ждёт бойцов");
    expect(el.querySelector('.dz-poster[data-spot="arena_facade"]')?.textContent).not.toContain("ARENA CUP");
    expect(hit("arena_line").dataset.kind).toBe("buy");
    expect(hit("arena_line").style.left).toBe("37.85%");
    await tap(hit("arena_line"));
    expect(path).toBe("/ads");
    expect(new URLSearchParams(search).get("district")).toBe("arena");
    expect(new URLSearchParams(search).get("spot")).toBe("arena_line");
  });

  it("Арена: tapping the facade poster goes to /arena, not to ad buying", async () => {
    m.lobby.data!.types[0].waiting = 3;
    m.ads = {
      data: {
        spots: [
          { key: "arena_facade", price_day: "1.5", on_sale: false, ad: null },
          { key: "arena_line", price_day: "1", on_sale: true, ad: null },
          { key: "arena_neon", price_day: "0.3", on_sale: true, ad: null },
          { key: "arena_banner", price_day: "0.5", on_sale: true, ad: null },
        ],
      },
    };
    await render("/district?d=arena");
    expect(el.querySelector(".dz-poster .t")?.textContent).toBe("3 ждут бой");
    expect(el.querySelector(".dz-poster .p")?.textContent).toBe("от 0.1 TON");
    await tap(hit("arena_facade"));
    expect(path).toBe("/arena");
    expect(search).toBe("");
  });

  it("Арена: tapping the gates opens the entry sheet with play, history and the live queue", async () => {
    m.lobby.data!.types[0].waiting = 3;
    await render("/district?d=arena");
    expect(el.querySelector(".az-entry")).toBeNull();
    await tap(hit("arena_gate"));
    const sheet = el.querySelector(".az-entry")!;
    expect(sheet.querySelector("#az-entry-title")?.textContent).toBe("Арена");
    expect(sheet.querySelector(".cc-sub")?.textContent).toContain("3 в очереди");
    const links = [...sheet.querySelectorAll("a")].map((a) => [a.getAttribute("href"), a.textContent]);
    expect(links).toEqual([
      ["/arena", "В бой"],
      ["/arena/history", "История боёв"],
    ]);
  });

  it("Арена: closed lobby hides the queue and keeps history in the gate sheet", async () => {
    m.lobby = { data: undefined, isError: true };
    await render("/district?d=arena");
    expect(el.querySelector(".dz-poster .tag")?.textContent).toBe("Арена");
    expect(el.querySelector(".dz-poster .t")?.textContent).toBe("Скоро откроем");
    expect(el.querySelector(".dz-poster .p")).toBeNull();
    expect(hit("arena_facade").getAttribute("aria-label")).toBe("Афиша Арены. Сейчас закрыта");
    await tap(hit("arena_gate"));
    const sheet = el.querySelector(".az-entry")!;
    expect(sheet.textContent).toContain("«Арена» пока закрыта");
    expect(sheet.textContent).toContain("История боёв по-прежнему доступна.");
    expect(sheet.querySelector('a[href="/arena"]')).toBeNull();
    expect(sheet.querySelector('a[href="/arena/history"]')?.textContent).toBe("История боёв");
  });
});

describe("district: link to a spot (?spot=, PR 6b)", () => {
  let frames: FrameRequestCallback[] = [];
  const flush = (n = 120) => {
    let t = performance.now();
    for (let i = 0; i < n && frames.length; i++) {
      const f = frames.splice(0);
      t += 16;
      f.forEach((cb) => cb(t));
    }
  };
  const midX = () => Number(/translate3d\((-?[\d.]+)px/.exec(el.querySelector<HTMLElement>(".dz-mid")!.style.transform)?.[1]);
  beforeEach(() => {
    frames = [];
    vi.stubGlobal("innerWidth", 390);
    vi.stubGlobal("innerHeight", 844);
    vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => frames.push(f));
    m.event.mockClear();
    m.ads = {
      data: {
        day: "2026-11-10",
        spots: [
          { key: "port_line", format: "line", price_day: "1", on_sale: true, ad: null },
          { key: "port_neon", format: "neon", price_day: "0.3", on_sale: true, ad: { id: 24, title: "BAR 24", subtitle: null, color: "violet", until: "2026-11-12" } },
        ],
      },
    };
  });

  it("an off-screen spot: one smooth rAF pan to it, then the ad card opens", async () => {
    await render("/district?d=port&spot=port_neon");
    expect(el.querySelector(".cad-card")).toBeNull();
    const start = midX();
    expect(start).toBe(restX("port", 390, 844)); // вход — в точке покоя, где места не режутся краем
    flush(3);
    const mid = midX();
    expect(mid).toBeLessThan(start); // едет вправо по улице (к воротам склада)
    expect(mid).toBeGreaterThan(-367);
    flush();
    expect(midX()).toBe(-367.5); // у правого края панорамы: (844·4/3 − 390) / 2
    expect(frames.length).toBe(0); // проезд кончился — кадров больше нет
    await act(async () => {
      await new Promise((r) => setTimeout(r, 700));
    });
    expect(el.querySelector(".cad-card .cc-title")?.textContent).toBe("BAR 24");
    expect(m.event).toHaveBeenCalledWith(24, "open", "2026-11-10");
  });

  it("reduced motion: no pan animation — the street jumps there and the card opens at once", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce") }));
    await render("/district?d=port&spot=port_neon");
    expect(midX()).toBe(-367.5);
    expect(el.querySelector(".cad-card .cc-title")?.textContent).toBe("BAR 24");
  });

  it("a free spot: only the pan, no card", async () => {
    m.ads.data!.spots[1].ad = null;
    await render("/district?d=port&spot=port_neon");
    flush();
    expect(midX()).toBe(-367.5);
    expect(el.querySelector(".cad-card")).toBeNull();
  });

  it("a spot already on screen: the street stays put, the card opens at once", async () => {
    m.ads = {
      data: {
        day: "2026-11-10",
        spots: [{ key: "rows_facade", format: "facade_screen", price_day: "1.5", on_sale: true, ad: { id: 11, title: "PIXEL CAFE", subtitle: null, color: "mint", until: "2026-11-12" } }],
      },
    };
    await render("/district?d=rows&spot=rows_facade");
    expect(frames.length).toBe(0);
    expect(midX()).toBe(restX("rows", 390, 844)); // улица стоит в точке покоя
    expect(el.querySelector(".cad-card .cc-title")?.textContent).toBe("PIXEL CAFE");
  });
});
