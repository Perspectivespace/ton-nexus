import { describe, expect, it } from "vitest";
import { withdrawAddress } from "./withdrawAddress";

// заведомо ненастоящие адреса нужной формы
const A = "UQ" + "a".repeat(46);
const B = "EQ" + "b".repeat(46);

describe("адрес в форме вывода", () => {
  it("только привязанный: берётся привязанный, набранное игнорируется", () => {
    expect(withdrawAddress({ lock: true, linked: A, typed: B, walletLoaded: true })).toEqual({ addr: A, problem: null });
  });

  it("только привязанный, кошелька нет: просьба привязать", () => {
    expect(withdrawAddress({ lock: true, linked: "", typed: B, walletLoaded: true })).toEqual({ addr: "", problem: "linkFirst" });
  });

  it("только привязанный, ответ про кошелёк ещё не пришёл: ждём, а не «привяжите»", () => {
    expect(withdrawAddress({ lock: true, linked: "", typed: null, walletLoaded: false }).problem).toBe("loading");
  });

  it("выключено: по умолчанию привязанный адрес, но его можно заменить", () => {
    expect(withdrawAddress({ lock: false, linked: A, typed: null, walletLoaded: true })).toEqual({ addr: A, problem: null });
    expect(withdrawAddress({ lock: false, linked: A, typed: ` ${B} `, walletLoaded: true })).toEqual({ addr: B, problem: null });
  });

  it("выключено: пустое поле и неверный формат", () => {
    expect(withdrawAddress({ lock: false, linked: "", typed: null, walletLoaded: true }).problem).toBe("enter");
    expect(withdrawAddress({ lock: false, linked: A, typed: "", walletLoaded: true }).problem).toBe("enter");
    expect(withdrawAddress({ lock: false, linked: "", typed: "UQ123", walletLoaded: true }).problem).toBe("format");
  });
});
