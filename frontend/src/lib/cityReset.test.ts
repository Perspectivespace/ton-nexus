import { describe, expect, it } from "vitest";
import { CITY_RESET_PHRASE, cityResetPhraseOk } from "./cityReset";

describe("контрольная фраза сброса", () => {
  it("принимает точную фразу и обрезает края", () => {
    expect(cityResetPhraseOk(CITY_RESET_PHRASE)).toBe(true);
    expect(cityResetPhraseOk(`  ${CITY_RESET_PHRASE}  `)).toBe(true);
  });

  it("отклоняет другой регистр и неполную фразу", () => {
    expect(cityResetPhraseOk("сбросить город")).toBe(false);
    expect(cityResetPhraseOk("СБРОСИТЬ")).toBe(false);
  });
});
