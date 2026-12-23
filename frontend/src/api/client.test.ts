// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./client";
import { setLang } from "@/i18n/core";
import * as toastMod from "@/components/ui/Toast";

describe("api 429 rate_limited handling", () => {
  const origFetch = globalThis.fetch;

  beforeEach(() => {
    setLang("ru");
  });

  afterEach(() => {
    globalThis.fetch = origFetch;
    vi.restoreAllMocks();
  });

  it("показывает RU-тост и кладёт retryAfter из JSON при detail=rate_limited", async () => {
    const spy = vi.spyOn(toastMod, "emitToast").mockImplementation(() => {});
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "rate_limited", retry_after: 12 }), {
        status: 429,
        headers: { "Content-Type": "application/json", "Retry-After": "12" },
      })
    );

    let err: unknown;
    try {
      await api("/api/v1/me/lang", { method: "PUT", body: JSON.stringify({ lang: "ru" }) });
    } catch (e) {
      err = e;
    }

    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(429);
    expect((err as ApiError).message).toBe("rate_limited");
    expect((err as ApiError).retryAfter).toBe(12);
    expect(spy).toHaveBeenCalledWith({ kind: "amber", title: "Слишком часто, подожди 12 с" });
  });

  it("берёт Retry-After из заголовка и локализует тост на EN", async () => {
    setLang("en");
    const spy = vi.spyOn(toastMod, "emitToast").mockImplementation(() => {});
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "rate_limited" }), {
        status: 429,
        headers: { "Content-Type": "application/json", "Retry-After": "7" },
      })
    );

    await expect(api("/api/v1/miner/claim", { method: "POST" })).rejects.toMatchObject({
      status: 429,
      retryAfter: 7,
    });
    expect(spy).toHaveBeenCalledWith({ kind: "amber", title: "Too many requests, wait 7 s" });
  });

  it("не показывает общий тост для точечных 429 (например, тикеты поддержки)", async () => {
    const spy = vi.spyOn(toastMod, "emitToast").mockImplementation(() => {});
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Подождите 3 минуты перед новым обращением" }), {
        status: 429,
        headers: { "Content-Type": "application/json" },
      })
    );

    await expect(api("/api/v1/support/tickets", { method: "POST" })).rejects.toMatchObject({
      status: 429,
      message: "Подождите 3 минуты перед новым обращением",
    });
    expect(spy).not.toHaveBeenCalled();
  });
});
