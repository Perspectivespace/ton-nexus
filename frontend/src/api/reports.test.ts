// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { ApiError } from "./client";
import { parseReportError } from "./reports";

describe("parseReportError", () => {
  it("читает code и message из detail-объекта жалоб", () => {
    const err = new ApiError(409, JSON.stringify({ code: "duplicate", message: "Вы уже жаловались на это задание" }));
    expect(parseReportError(err)).toEqual({
      status: 409,
      code: "duplicate",
      message: "Вы уже жаловались на это задание",
    });
  });

  it("429 too_soon и daily_limit не путаются с общим rate_limited", () => {
    expect(parseReportError(new ApiError(429, JSON.stringify({ code: "too_soon", message: "wait" }))).code).toBe("too_soon");
    expect(parseReportError(new ApiError(429, JSON.stringify({ code: "daily_limit", message: "limit" }))).code).toBe("daily_limit");
  });
});
