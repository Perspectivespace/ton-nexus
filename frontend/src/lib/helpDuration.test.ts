import { describe, expect, it } from "vitest";
import { fillTimeout } from "./helpDuration";

describe("длительность набора арены", () => {
  it("целые минуты и секунды на обоих языках", () => {
    expect(fillTimeout(180, "ru")).toBe("3 минуты");
    expect(fillTimeout(60, "ru")).toBe("1 минуту");
    expect(fillTimeout(90, "ru")).toBe("1 минуту 30 секунд");
    expect(fillTimeout(45, "ru")).toBe("45 секунд");
    expect(fillTimeout(180, "en")).toBe("3 minutes");
    expect(fillTimeout(60, "en")).toBe("1 minute");
    expect(fillTimeout(90, "en")).toBe("1 minute 30 seconds");
    expect(fillTimeout(1, "en")).toBe("1 second");
  });

  it("мусор не подменяется нулём", () => {
    expect(fillTimeout(Number.NaN, "ru")).toBe("");
    expect(fillTimeout(-1, "en")).toBe("");
  });
});
