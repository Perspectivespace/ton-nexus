import { describe, expect, it } from "vitest";
import { hasGuideAnchor, ownerTourDecision } from "./ownerTour";

const base = {
  allowed: true,
  loading: false,
  meFailed: false,
  serverDone: false as boolean | undefined,
  localDone: false,
  hashAnchor: false,
  replay: false,
};

describe("экскурсия гида: решения", () => {
  it("якорь: любой непустой hash", () => {
    expect(hasGuideAnchor("#card-miner_base_rate")).toBe(true);
    expect(hasGuideAnchor("#miner")).toBe(true);
    expect(hasGuideAnchor("#kassa")).toBe(true);
    expect(hasGuideAnchor("")).toBe(false);
    expect(hasGuideAnchor("#")).toBe(false);
  });

  it("первый вход владельца без якоря — показать", () => {
    expect(ownerTourDecision(base)).toBe("show");
  });

  it("якорь откладывает экскурсию", () => {
    expect(ownerTourDecision({ ...base, hashAnchor: true })).toBe("postpone");
  });

  it("без прав не показывать", () => {
    expect(ownerTourDecision({ ...base, allowed: false })).toBe("hide");
  });

  it("повтор по кнопке показывает даже после прохождения", () => {
    expect(ownerTourDecision({ ...base, serverDone: true, localDone: true, replay: true })).toBe("show");
  });

  it("сервер главный, устройство запасное", () => {
    expect(ownerTourDecision({ ...base, serverDone: true })).toBe("hide");
    expect(ownerTourDecision({ ...base, serverDone: false, localDone: true })).toBe("resync");
    expect(ownerTourDecision({ ...base, serverDone: undefined, meFailed: true, localDone: true })).toBe("hide");
    expect(ownerTourDecision({ ...base, loading: true })).toBe("wait");
  });
});
