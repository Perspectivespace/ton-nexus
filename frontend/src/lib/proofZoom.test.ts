import { describe, expect, it } from "vitest";
import { clampPan, clampZoom, pinchScale, PROOF_ZOOM_MAX } from "./proofZoom";

describe("proofZoom", () => {
  it("держит масштаб от 1 до 4", () => {
    expect(clampZoom(0.2)).toBe(1);
    expect(clampZoom(9)).toBe(PROOF_ZOOM_MAX);
    expect(pinchScale(1, 100, 250)).toBe(2.5);
    expect(pinchScale(2, 100, 400)).toBe(4);
  });

  it("при масштабе 1 сдвиг сбрасывается", () => {
    expect(clampPan(40, -20, 1, 360, 640)).toEqual({ x: 0, y: 0 });
    const p = clampPan(999, -999, 2, 360, 640);
    expect(p.x).toBe(180);
    expect(p.y).toBe(-320);
  });
});
