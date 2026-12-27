// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { parseReferralCode } from "./referral";

describe("реферальный код", () => {
  it("принимает только ref_<id> с ненулевым номером", () => {
    expect(parseReferralCode("ref_12")).toBe("ref_12");
    expect(parseReferralCode(" ref_3 ")).toBe("ref_3");
    expect(parseReferralCode("ref_0")).toBeNull();
    expect(parseReferralCode("ref_ab")).toBeNull();
    expect(parseReferralCode("district-rows")).toBeNull();
    expect(parseReferralCode("")).toBeNull();
  });
});
