import { describe, expect, it } from "vitest";
import {
  ARENA_GATES, ARENA_PANELS, ART_ASPECT, cameraXFor, restX, surfaceOnScreen, districtFromStart, isFinalArt, LANES, LAYERS, layerBoxWidth, layerFiles, layerX, layersFor, lookFor, neighbours, OWN_FAR, panRange,
  SCENE_DISTRICTS, SPRITE_ASPECT, SPRITE_FILE, streetScreens, streetWidth, SURFACES, surfaceBounds,
} from "./districts";

type Fs = { existsSync(path: URL): boolean; statSync(path: URL): { size: number }; readFileSync(path: URL): Uint8Array };
const fs = (globalThis as unknown as { process: { getBuiltinModule(id: string): Fs } }).process.getBuiltinModule("node:fs");
const asset = (file: string) => new URL(`../assets/districts/${file}.webp`, import.meta.url);

describe("districts: layers and speeds", () => {
  it("four layers at 0.25 / 0.55 / 1 / 1.3, bottom to top", () => {
    expect(LAYERS).toEqual([
      { id: "sky", k: 0.25 },
      { id: "far", k: 0.55 },
      { id: "mid", k: 1 },
      { id: "near", k: 1.3 },
    ]);
  });

  it("day and night are drawn; dawn and dusk are a tint", () => {
    expect(lookFor("day")).toEqual({ art: "day", tint: null });
    expect(lookFor("night")).toEqual({ art: "night", tint: null });
    expect(lookFor("dawn")).toEqual({ art: "day", tint: "dawn" });
    expect(lookFor("dusk")).toEqual({ art: "night", tint: "dusk" });
  });

  it("files: 4 layers (own far plan for final districts, shared skyline for sketches), one flattened image on low-end; every file exists", () => {
    expect(OWN_FAR).toEqual(["rows", "port", "arena"]);
    expect(layerFiles("rows", "night", false).map((f) => f.file)).toEqual(["rows-night-sky", "rows-night-far", "rows-night-mid", "rows-night-near"]);
    expect(layerFiles("port", "day", false).map((f) => f.file)).toEqual(["port-day-sky", "port-day-far", "port-day-mid", "port-day-near"]);
    expect(layerFiles("port", "day", true)).toEqual([{ id: "flat", file: "port-day-flat" }]);
    expect(layerFiles("arena", "night", false).map((f) => f.file)).toEqual(["arena-night-sky", "arena-night-far", "arena-night-mid", "arena-night-near"]);
    expect(layerFiles("arena", "day", true)).toEqual([{ id: "flat", file: "arena-day-flat" }]);
    let total = 0;
    for (const d of SCENE_DISTRICTS)
      for (const art of ["day", "night"] as const)
        for (const lite of [false, true])
          for (const { file } of layerFiles(d, art, lite)) {
            expect(fs.existsSync(asset(file)), file).toBe(true);
            total += fs.statSync(asset(file)).size;
          }
    // финальный район — сцена слоёв < 290 КБ (04.12.2026: запас над дневной «Ареной», не выше ~300);
    // сведённая картинка — до 100 КБ; черновой район — до ~300 КБ
    for (const d of SCENE_DISTRICTS)
      for (const art of ["day", "night"] as const) {
        const one = layerFiles(d, art, false).reduce((s, { file }) => s + fs.statSync(asset(file)).size, 0);
        expect(one, `${d}-${art}`).toBeLessThan((OWN_FAR.includes(d) ? 290 : 300) * 1024);
        if (OWN_FAR.includes(d)) expect(fs.statSync(asset(`${d}-${art}-flat`)).size).toBeLessThan(100 * 1024);
      }
    expect(total).toBeGreaterThan(0);
  });

  it("neighbours with their own scene (centre is the main page)", () => {
    expect(neighbours("rows")).toEqual(["port"]);
    expect(neighbours("port")).toEqual(["rows", "arena"]);
    expect(neighbours("arena")).toEqual(["port"]);
  });
});

describe("districts: street geometry", () => {
  it("street fills the screen height and is ~2.9 screens wide on phones", () => {
    expect(streetWidth(390, 844)).toBe(Math.round(844 * ART_ASPECT));
    expect(streetScreens(390, 844)).toBeCloseTo(2.89, 1);
    expect(streetScreens(360, 780)).toBeCloseTo(2.89, 1);
    expect(streetWidth(1400, 600)).toBe(1400); // широкий экран: улица не уже экрана
    expect(panRange(1400, 600)).toBe(0);
  });

  it("no layer ever shows its edge across the whole pan", () => {
    for (const [vw, vh] of [[360, 780], [390, 844], [430, 932], [768, 1024]]) {
      const r = panRange(vw, vh);
      for (const { k } of LAYERS) {
        const box = layerBoxWidth(k, vw, vh);
        expect(box).toBeGreaterThanOrEqual(vw);
        for (const x of [-r, -r / 2, 0, r / 2, r]) expect(Math.abs(layerX(k, x))).toBeLessThanOrEqual((box - vw) / 2 + 1);
      }
      expect(layerBoxWidth(1, vw, vh)).toBe(streetWidth(vw, vh)); // улица — ровно рисунок
    }
  });

  it("far layers move slower than the street, near layer faster", () => {
    expect(layerX(0.25, 100)).toBe(25);
    expect(layerX(1.3, -100)).toBeCloseTo(-130);
  });

  it("rows near moves with the street; port and arena stay at 1.3", () => {
    expect(layersFor("rows")).toEqual([
      { id: "sky", k: 0.25 },
      { id: "far", k: 0.55 },
      { id: "mid", k: 1 },
      { id: "near", k: 1 },
    ]);
    expect(layersFor("port")).toBe(LAYERS);
    expect(layersFor("arena")).toBe(LAYERS);
    expect(layersFor("port").find((l) => l.id === "near")?.k).toBe(1.3);
  });
});

describe("districts: launch link and street lanes", () => {
  it("start_param district-rows / district-port / district-arena", () => {
    expect(districtFromStart("district-rows")).toBe("rows");
    expect(districtFromStart("district-port")).toBe("port");
    expect(districtFromStart("district-arena")).toBe("arena");
    expect(districtFromStart("district-centre")).toBeNull();
    expect(districtFromStart("fps1")).toBeNull();
    expect(districtFromStart(undefined)).toBeNull();
  });

  it("arena is final painted art: webp layers, four ad spots in SURFACES", () => {
    expect(isFinalArt("arena")).toBe(true);
    expect(SURFACES.arena).toBe(ARENA_PANELS);
    expect(ARENA_PANELS.map((s) => s.spot)).toEqual(["arena_facade", "arena_line", "arena_neon", "arena_banner"]);
    expect(ARENA_PANELS.map((s) => s.kind)).toEqual(["facade_screen", "line", "neon", "banner"]);
    for (const s of ARENA_PANELS) {
      expect(s.x).toBeGreaterThan(0);
      expect(s.y).toBeGreaterThan(0);
      expect(s.x + s.w).toBeLessThan(1);
      expect(s.y + s.h).toBeLessThan(1);
    }
  });

  it("lanes stay inside the picture", () => {
    for (const d of SCENE_DISTRICTS) {
      expect(LANES[d].length).toBeGreaterThan(0);
      for (const l of LANES[d]) {
        expect(l.y).toBeGreaterThan(0);
        expect(l.y + l.h).toBeLessThan(1);
        expect(l.dur[0]).toBeLessThanOrEqual(l.dur[1]);
      }
    }
  });
});

/** размер картинки WebP по заголовку (VP8X / VP8L / VP8) */
function webpSize(b: Uint8Array): { w: number; h: number } {
  const tag = String.fromCharCode(...b.slice(12, 16));
  if (tag === "VP8X") return { w: 1 + (b[24] | (b[25] << 8) | (b[26] << 16)), h: 1 + (b[27] | (b[28] << 8) | (b[29] << 16)) };
  if (tag === "VP8L") {
    const v = b[21] | (b[22] << 8) | (b[23] << 16) | (b[24] << 24);
    return { w: (v & 0x3fff) + 1, h: ((v >> 14) & 0x3fff) + 1 };
  }
  return { w: (b[26] | (b[27] << 8)) & 0x3fff, h: (b[28] | (b[29] << 8)) & 0x3fff };
}

describe("districts: final «Неон-ряды» — ad surfaces and street life", () => {
  it("four ad surfaces on the street art, one per backend spot, inside the frame", () => {
    const rows = SURFACES.rows ?? [];
    expect(rows.map((s) => s.spot).sort()).toEqual(["rows_banner", "rows_facade", "rows_line", "rows_neon"]);
    expect(rows.map((s) => s.kind).sort()).toEqual(["banner", "facade_screen", "line", "neon"]);
    for (const s of rows) {
      expect(s.x).toBeGreaterThan(0);
      expect(s.y).toBeGreaterThan(0);
      expect(s.x + s.w).toBeLessThan(1);
      expect(s.y + s.h).toBeLessThan(1);
    }
  });

  it("Порт: four ad surfaces (crane boom ticker, containers, sky-tram station, warehouse gate), inside the frame", () => {
    const port = SURFACES.port ?? [];
    expect(port.map((s) => s.spot)).toEqual(["port_line", "port_banner_cargo", "port_banner_tram", "port_neon"]);
    expect(port.map((s) => s.kind)).toEqual(["line", "banner", "banner", "neon"]);
    for (const s of port) {
      const b = surfaceBounds(s);
      expect(b.x).toBeGreaterThan(0);
      expect(b.y).toBeGreaterThan(0);
      expect(b.x + b.w).toBeLessThan(1);
      expect(b.y + b.h).toBeLessThan(1);
    }
    // строка идёт вдоль наклонной стрелы крана: габарит с наклоном выше и ниже самой строки
    const line = port[0];
    expect(line.rot).toBeGreaterThan(0);
    const b = surfaceBounds(line);
    expect(b.h).toBeGreaterThan(line.h * 2);
    expect(b.y + b.h / 2).toBeCloseTo(line.y + line.h / 2, 6);
  });

  it("Арена: golden gates sit below the neon sign, inside the frame, and are not an ad surface", () => {
    const n = ARENA_PANELS.find((s) => s.spot === "arena_neon")!;
    expect(ARENA_GATES.y).toBeGreaterThan(n.y + n.h);
    expect(ARENA_GATES.x).toBeGreaterThanOrEqual(0);
    expect(ARENA_GATES.y).toBeGreaterThanOrEqual(0);
    expect(ARENA_GATES.x + ARENA_GATES.w).toBeLessThanOrEqual(1);
    expect(ARENA_GATES.y + ARENA_GATES.h).toBeLessThanOrEqual(1);
    expect(SURFACES.arena?.some((s) => s.spot === "arena_gate")).toBe(false);
    // at 360 and 390 the hit stays above the 44 px minimum
    for (const [vw, vh] of [[390, 844], [360, 640]]) {
      const sw = Math.max(vw, Math.round(vh * ART_ASPECT));
      expect(ARENA_GATES.w * sw).toBeGreaterThanOrEqual(44);
      expect(ARENA_GATES.h * vh).toBeGreaterThanOrEqual(44);
    }
  });

  it("Арена: four ad surfaces (bowl facade screen, ring ticker, gate sign, sky holo-banner), inside the frame", () => {
    const arena = SURFACES.arena ?? [];
    expect(arena).toBe(ARENA_PANELS);
    expect(arena.map((s) => s.spot)).toEqual(["arena_facade", "arena_line", "arena_neon", "arena_banner"]);
    expect(arena.map((s) => s.kind)).toEqual(["facade_screen", "line", "neon", "banner"]);
    for (const s of arena) {
      expect(s.rot).toBeUndefined();
      const b = surfaceBounds(s);
      expect(b.x).toBeGreaterThan(0);
      expect(b.y).toBeGreaterThanOrEqual(0);
      expect(b.x + b.w).toBeLessThan(1);
      expect(b.y + b.h).toBeLessThan(1);
    }
    // голо-баннер — в чистом небе над кольцом, выше экрана на фасаде
    expect(arena[3].y + arena[3].h).toBeLessThan(arena[0].y);
    // вывеска — ниже строки, строка — ниже экрана
    expect(arena[2].y).toBeGreaterThan(arena[1].y + arena[1].h);
    expect(arena[1].y).toBeGreaterThan(arena[0].y + arena[0].h);
  });

  it("street-life lanes never cross an ad surface (rotated surfaces by their bounds; lanes ride their whole stretch)", () => {
    for (const d of SCENE_DISTRICTS)
      for (const l of LANES[d])
        for (const s of SURFACES[d] ?? []) {
          const b = surfaceBounds(s);
          const [x0, x1] = l.x ?? [-0.1, 1.1];
          const apart = l.y + l.h <= b.y || l.y >= b.y + b.h || x1 <= b.x || x0 >= b.x + b.w;
          expect(apart, `${d} ${l.kind}@${l.y} × ${s.spot}`).toBe(true);
        }
  });

  it("Порт street life: sprites (tram on the viaduct, boat on the canal, drone, hover-car) matching their proportions", () => {
    const port = LANES.port;
    expect(port.every((l) => l.sprite)).toBe(true);
    expect(new Set(port.map((l) => l.sprite))).toEqual(new Set(["tram", "boat", "drone", "car"]));
    for (const l of port) {
      const file = new URL(`../assets/districts/life/${SPRITE_FILE[l.sprite!]}.webp`, import.meta.url);
      const { w, h } = webpSize(fs.readFileSync(file));
      expect(w / h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect((l.w * ART_ASPECT) / l.h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect(fs.statSync(file).size).toBeLessThan(12 * 1024);
    }
    // трамвай — только по эстакаде (не над краном и не перед складом), катер — только по воде
    const tram = port.find((l) => l.sprite === "tram")!;
    expect(tram.x).toEqual([0.39, 0.84]);
    const boat = port.find((l) => l.sprite === "boat")!;
    expect(boat.x![1]).toBeLessThanOrEqual(0.5);
    expect(boat.y).toBeGreaterThan(0.67); // ниже стенки дальнего причала — на воде
    expect(boat.y + boat.h).toBeLessThan(0.7); // выше тумб ближнего причала
  });

  it("rows street life is drawn sprites whose lane size matches the sprite proportions", () => {
    const rows = LANES.rows;
    expect(rows.every((l) => l.sprite)).toBe(true);
    expect(new Set(rows.map((l) => l.sprite))).toEqual(new Set(["car", "drone", "walker"]));
    for (const l of rows) {
      const file = new URL(`../assets/districts/life/${SPRITE_FILE[l.sprite!]}.webp`, import.meta.url);
      const { w, h } = webpSize(fs.readFileSync(file));
      expect(w / h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect((l.w * ART_ASPECT) / l.h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect(fs.statSync(file).size).toBeLessThan(12 * 1024);
    }
    const walker = rows.find((l) => l.sprite === "walker")!;
    expect(walker.y + walker.h).toBeLessThan(0.93); // ноги на мостовой, не под ближним планом
    expect(walker.bob).toBeGreaterThan(0);
  });

  it("rows walker keeps to the open pavement between the stalls, never over the front crates", () => {
    // ящики ближнего плана «Неон-рядов» (замер по альфе rows-*-near): слева до 0,24 и справа от 0,81 ширины улицы
    const CRATES_LEFT = 0.24;
    const CRATES_RIGHT = 0.81;
    const walker = LANES.rows.find((l) => l.sprite === "walker")!;
    expect(walker.x).toBeDefined();
    const [from, to] = walker.x!;
    expect(from).toBeGreaterThan(CRATES_LEFT); // левый край спрайта (с плащом) правее левых ящиков
    expect(to).toBeLessThan(CRATES_RIGHT); // правый край спрайта левее правых ящиков
    expect(to - from).toBeGreaterThan(walker.w * 4); // путь остаётся прогулкой, а не топтанием на месте
    // скорость шага прежняя (~0,05 ширины улицы в секунду), иначе прохожий «плывёт»
    for (const ms of walker.dur) expect((to - from - walker.w) / (ms / 1000)).toBeGreaterThan(0.035);
    for (const ms of walker.dur) expect((to - from - walker.w) / (ms / 1000)).toBeLessThan(0.065);
  });

  it("Арена street life: VIP shuttle and plaza spectator, matching their proportions", () => {
    const arena = LANES.arena;
    expect(arena.every((l) => l.sprite)).toBe(true);
    expect(new Set(arena.map((l) => l.sprite))).toEqual(new Set(["shuttle", "spectator"]));
    for (const l of arena) {
      const file = new URL(`../assets/districts/life/${SPRITE_FILE[l.sprite!]}.webp`, import.meta.url);
      const { w, h } = webpSize(fs.readFileSync(file));
      expect(w / h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect((l.w * ART_ASPECT) / l.h).toBeCloseTo(SPRITE_ASPECT[l.sprite!], 1);
      expect(fs.statSync(file).size).toBeLessThan(12 * 1024);
    }
    const shuttle = arena.find((l) => l.sprite === "shuttle")!;
    expect(shuttle.y).toBeGreaterThan(0.0984); // ниже голо-баннера
    expect(shuttle.y + shuttle.h).toBeLessThan(0.15);
    expect(shuttle.bob).toBeUndefined();
    const spectator = arena.find((l) => l.sprite === "spectator")!;
    expect(spectator.y).toBeGreaterThanOrEqual(ARENA_GATES.y + ARENA_GATES.h); // ниже ворот и плашки «Вход»
    expect(spectator.y + spectator.h).toBeLessThan(0.915); // выше полоски районов
    expect(spectator.bob).toBeGreaterThan(0);
  });
});

describe("camera to a spot (PR 6b)", () => {
  const sw = 1125; // 390×844: улица 844 · 4/3
  const range = (sw - 390) / 2;
  it("centres the spot on screen, within the pan range", () => {
    const facade = SURFACES.rows!.find((s) => s.spot === "rows_facade")!;
    const x = cameraXFor(facade, sw, range);
    expect(x).toBeCloseTo(-(0.423 + 0.08 - 0.5) * sw, 5);
    expect(surfaceOnScreen(facade, x, sw, 390)).toBe(true);
    const neon = SURFACES.port!.find((s) => s.spot === "port_neon")!;
    expect(surfaceOnScreen(neon, 0, sw, 390)).toBe(false); // ворота склада — у правого края улицы
    const xn = cameraXFor(neon, sw, range);
    expect(xn).toBe(-range); // дальше края не едет
    expect(surfaceOnScreen(neon, xn, sw, 390)).toBe(true);
    // тот же расчёт на 360×780
    const sw2 = 1040;
    expect(surfaceOnScreen(neon, cameraXFor(neon, sw2, (sw2 - 360) / 2), sw2, 360)).toBe(true);
  });
  it("the tilted crane line uses its rotated bounds", () => {
    const line = SURFACES.port!.find((s) => s.spot === "port_line")!;
    const b = surfaceBounds(line);
    expect(cameraXFor(line, sw, range)).toBeCloseTo(-(b.x + b.w / 2 - 0.5) * sw, 5);
  });
});

describe("restX: точка покоя камеры не режет места рекламы краем экрана", () => {
  const screens: [number, number][] = [[360, 780], [390, 844], [412, 892], [411, 870], [430, 932]];
  for (const d of SCENE_DISTRICTS.filter((d) => SURFACES[d]?.length))
    for (const [vw, vh] of screens)
      it(`${d} ${vw}×${vh}`, () => {
        const x = restX(d, vw, vh);
        const sw = streetWidth(vw, vh);
        expect(Math.abs(x)).toBeLessThanOrEqual(panRange(vw, vh));
        let full = 0;
        for (const s of SURFACES[d]!) {
          const b = surfaceBounds(s);
          const left = vw / 2 + (b.x - 0.5) * sw + x;
          const right = left + b.w * sw;
          const inside = left >= 0 && right <= vw;
          const outside = right <= 0 || left >= vw;
          expect(inside || outside, s.spot).toBe(true);
          if (surfaceOnScreen(s, x, sw, vw, 6)) full++;
        }
        expect(full).toBeGreaterThanOrEqual(2); // на экране — хотя бы два места целиком
      });
});
