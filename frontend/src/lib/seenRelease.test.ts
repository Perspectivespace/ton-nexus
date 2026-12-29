// @vitest-environment jsdom
import { describe, expect, it, beforeEach } from "vitest";
import { readSeenRelease, writeSeenRelease } from "./seenRelease";

describe("seenRelease", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("starts at 0 and stores the closed release number", () => {
    expect(readSeenRelease()).toBe(0);
    writeSeenRelease(4);
    expect(readSeenRelease()).toBe(4);
  });
});
