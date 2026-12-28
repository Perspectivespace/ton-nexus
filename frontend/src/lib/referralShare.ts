import { WebApp } from "@/lib/telegram";

/** Что копировать и чем делиться: ссылка, если сервер её собрал, иначе код. */
export function invitePayload(inviteUrl: string | null | undefined, refCode: string): string {
  const url = (inviteUrl || "").trim();
  return url || refCode;
}

/** Диалог «Поделиться» Telegram. url обязателен: без ссылки бота шарим сам код как текст. */
export function telegramShareUrl(inviteUrl: string | null | undefined, text: string, refCode: string): string {
  const payload = invitePayload(inviteUrl, refCode);
  const share = new URL("https://t.me/share/url");
  share.searchParams.set("url", inviteUrl?.trim() || payload);
  share.searchParams.set("text", text);
  return share.toString();
}

/**
 * Открыть «Поделиться в Telegram»: внутри Mini App — openTelegramLink, иначе новая вкладка.
 * Старый клиент, который бросает исключение, тоже уходит в запасной путь.
 */
export function openTelegramShare(shareUrl: string): boolean {
  try {
    if (typeof WebApp?.openTelegramLink === "function" && WebApp.platform !== "unknown") {
      WebApp.openTelegramLink(shareUrl);
      return true;
    }
    if (typeof WebApp?.openLink === "function" && WebApp.platform !== "unknown") {
      WebApp.openLink(shareUrl);
      return true;
    }
  } catch {
    /* старый клиент — ниже обычное окно */
  }
  window.open(shareUrl, "_blank", "noopener,noreferrer");
  return true;
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* запасной путь ниже */
  }
  try {
    const el = document.createElement("textarea");
    el.value = text;
    el.setAttribute("readonly", "");
    el.style.position = "fixed";
    el.style.left = "-9999px";
    document.body.appendChild(el);
    el.select();
    const ok = document.execCommand("copy");
    el.remove();
    return ok;
  } catch {
    return false;
  }
}

export function rewardOn(ton: string | number | null | undefined): boolean {
  const n = Number(ton);
  return Number.isFinite(n) && n > 0;
}
