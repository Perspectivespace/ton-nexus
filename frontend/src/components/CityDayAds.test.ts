// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { AD_SPOT_BOX } from "./CityAdSpots";
import {
  DAY_ADS,
  dayAdPlaqueBox,
  frameBoxesNear,
  hiddenDayAdPanels,
  shownCentreAdSpots,
} from "./CityDayAds";
import type { CityAdSpotOnBoard } from "@/api/hooks";

const spot = (key: string, ad: boolean, on_sale = true): CityAdSpotOnBoard => ({
  key,
  format: key === "tower_line" ? "line" : key.startsWith("neon") ? "neon" : "banner",
  title: key,
  on_sale,
  price_day: "1",
  ad: ad
    ? { id: 1, title: "AD", subtitle: null, body: null, link_url: null, link_kind: null, color: "cyan", until: "" }
    : null,
});

const FREE = [
  spot("tower_line", false),
  spot("banner_sky", false),
  spot("banner_street", false),
  spot("neon_left", false),
  spot("neon_right", false),
];

describe("дневные панели Центра и рекламные места", () => {
  it("на главной вне «Прогулки» свободные места не прячут панели", () => {
    expect(shownCentreAdSpots(FREE, false)).toEqual([]);
    expect(hiddenDayAdPanels(FREE, false)).toEqual([]);
  });

  it("в «Прогулке» свободные banner_sky и banner_street прячут обе панели", () => {
    expect(hiddenDayAdPanels(FREE, true).sort()).toEqual([0, 1]);
  });

  it("проданное место прячет панель и на главной", () => {
    expect(hiddenDayAdPanels([spot("banner_street", true)], false)).toEqual([1]);
    expect(hiddenDayAdPanels([spot("banner_sky", true)], false)).toEqual([0]);
  });

  it("видимые панели не пересекаются и не стоят вплотную к показанным местам", () => {
    for (const walk of [false, true]) {
      for (const sold of [false, true]) {
        const spots = FREE.map((s) => ({ ...s, ad: sold && s.key !== "tower_line" ? spot(s.key, true).ad : s.ad }));
        const hide = new Set(hiddenDayAdPanels(spots, walk));
        const shown = shownCentreAdSpots(spots, walk);
        for (let i = 0; i < DAY_ADS.length; i++) {
          if (hide.has(i)) continue;
          const plaque = dayAdPlaqueBox(i);
          for (const key of shown) {
            const [x, y, w, h] = AD_SPOT_BOX[key];
            expect(frameBoxesNear(plaque, { x, y, w, h }), `${walk ? "walk" : "home"} ${sold ? "sold" : "free"} panel ${i} × ${key}`).toBe(
              false,
            );
          }
        }
      }
    }
  });
});
