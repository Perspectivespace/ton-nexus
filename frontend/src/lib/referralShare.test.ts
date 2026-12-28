// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

const tg = vi.hoisted(() => ({ WebApp: undefined as unknown }));
vi.mock("@/lib/telegram", () => ({
  get WebApp() {
    return tg.WebApp;
  },
}));

import { copyText, invitePayload, openTelegramShare, rewardOn, telegramShareUrl } from "./referralShare";

describe("приглашение: ссылка и шаринг", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tg.WebApp = undefined;
  });

  it("без invite_url копируем код", () => {
    expect(invitePayload("https://t.me/nexusbot?start=ref_7", "ref_7")).toBe("https://t.me/nexusbot?start=ref_7");
    expect(invitePayload(null, "ref_7")).toBe("ref_7");
    expect(invitePayload("  ", "ref_7")).toBe("ref_7");
  });

  it("share/url кодирует ссылку и текст", () => {
    const url = telegramShareUrl("https://t.me/nexusbot?start=ref_7", "Join Neon Nexus", "ref_7");
    expect(url.startsWith("https://t.me/share/url?")).toBe(true);
    const q = new URL(url).searchParams;
    expect(q.get("url")).toBe("https://t.me/nexusbot?start=ref_7");
    expect(q.get("text")).toBe("Join Neon Nexus");
  });

  it("без ссылки шарим код как текст", () => {
    const url = telegramShareUrl(null, "Код ref_7", "ref_7");
    const q = new URL(url).searchParams;
    expect(q.get("url")).toBe("ref_7");
    expect(q.get("text")).toBe("Код ref_7");
  });

  it("внутри Telegram — openTelegramLink, иначе новая вкладка", () => {
    const w = { platform: "ios", openTelegramLink: vi.fn(), openLink: vi.fn() };
    tg.WebApp = w;
    openTelegramShare("https://t.me/share/url?url=x");
    expect(w.openTelegramLink).toHaveBeenCalledWith("https://t.me/share/url?url=x");

    const open = vi.spyOn(window, "open").mockReturnValue(null);
    tg.WebApp = { platform: "unknown" };
    openTelegramShare("https://t.me/share/url?url=y");
    expect(open).toHaveBeenCalledWith("https://t.me/share/url?url=y", "_blank", "noopener,noreferrer");
  });

  it("награда включена только если сумма больше нуля", () => {
    expect(rewardOn("0.05")).toBe(true);
    expect(rewardOn("0")).toBe(false);
    expect(rewardOn("0.00")).toBe(false);
    expect(rewardOn(null)).toBe(false);
  });

  it("clipboard пишет текст", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: write } });
    await expect(copyText("ref_3")).resolves.toBe(true);
    expect(write).toHaveBeenCalledWith("ref_3");
  });
});
