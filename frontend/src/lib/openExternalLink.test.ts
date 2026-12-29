// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

const tg = vi.hoisted(() => ({ WebApp: undefined as unknown }));
vi.mock("@/lib/telegram", () => ({
  get WebApp() {
    return tg.WebApp;
  },
}));

import { externalLinkKind, isHttpUrl, openExternalLink } from "./openExternalLink";

describe("внешняя ссылка", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tg.WebApp = undefined;
  });

  it("тип по адресу: t.me и telegram.me — telegram, сайт — web", () => {
    expect(externalLinkKind("https://t.me/nexus")).toBe("telegram");
    expect(externalLinkKind("https://telegram.me/nexus")).toBe("telegram");
    expect(externalLinkKind("https://example.com/a")).toBe("web");
  });

  it("только http(s)", () => {
    expect(isHttpUrl("https://t.me/x")).toBe(true);
    expect(isHttpUrl("http://example.com")).toBe(true);
    for (const bad of ["javascript:alert(1)", "", null, "t.me/x", "ftp://x.org"]) expect(isHttpUrl(bad)).toBe(false);
    expect(openExternalLink("javascript:alert(1)")).toBe(false);
  });

  it("t.me — openTelegramLink, сайт — openLink", () => {
    const w = { platform: "ios", openTelegramLink: vi.fn(), openLink: vi.fn() };
    tg.WebApp = w;
    openExternalLink("https://t.me/nexus");
    openExternalLink("https://example.com/");
    expect(w.openTelegramLink).toHaveBeenCalledWith("https://t.me/nexus");
    expect(w.openLink).toHaveBeenCalledWith("https://example.com/");
    expect(w.openTelegramLink).toHaveBeenCalledTimes(1);
    expect(w.openLink).toHaveBeenCalledTimes(1);
  });

  it("явный kind важнее адреса", () => {
    const w = { platform: "android", openTelegramLink: vi.fn(), openLink: vi.fn() };
    tg.WebApp = w;
    openExternalLink("https://t.me/nexus", "web");
    expect(w.openLink).toHaveBeenCalledWith("https://t.me/nexus");
    expect(w.openTelegramLink).not.toHaveBeenCalled();
  });

  it("вне Telegram или если Telegram упал — новая вкладка без opener", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    tg.WebApp = { platform: "unknown", openLink: vi.fn() };
    openExternalLink("https://example.com/");
    tg.WebApp = { platform: "android", openTelegramLink: () => { throw new Error("old"); } };
    openExternalLink("https://t.me/x");
    expect(open).toHaveBeenNthCalledWith(1, "https://example.com/", "_blank", "noopener,noreferrer");
    expect(open).toHaveBeenNthCalledWith(2, "https://t.me/x", "_blank", "noopener,noreferrer");
  });
});
