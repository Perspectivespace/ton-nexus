export const CITY_RESET_PHRASE = "СБРОСИТЬ ГОРОД";
export const CITY_RESET_DELAY_MS = 3000;

export function cityResetPhraseOk(value: string, expected = CITY_RESET_PHRASE): boolean {
  return value.trim() === expected;
}
