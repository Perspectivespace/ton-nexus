import { WebApp } from "@/lib/telegram";

const TELEGRAM_HOSTS = new Set(["t.me", "telegram.me", "telegram.dog"]);

/** http(s)-ссылка, которую можно открыть снаружи Mini App. */
export function isHttpUrl(url: string | null | undefined): url is string {
  if (!url) return false;
  try {
    const protocol = new URL(url).protocol;
    return protocol === "https:" || protocol === "http:";
  } catch {
    return false;
  }
}

/** t.me / telegram.me / telegram.dog — ссылка Telegram, иначе обычный сайт. */
export function externalLinkKind(url: string): "telegram" | "web" {
  try {
    const host = new URL(url).hostname.toLowerCase().replace(/\.$/, "");
    return TELEGRAM_HOSTS.has(host) ? "telegram" : "web";
  } catch {
    return "web";
  }
}

/**
 * Открыть внешнюю ссылку: t.me — внутри Telegram (openTelegramLink), сайт — во внешнем браузере (openLink).
 * Вне Telegram или в старом клиенте — новая вкладка без доступа к нашему окну.
 * kind можно передать явно (реклама уже знает тип); иначе тип берётся из адреса.
 */
export function openExternalLink(url: string, kind?: "telegram" | "web" | null): boolean {
  if (!isHttpUrl(url)) return false;
  const resolved = kind ?? externalLinkKind(url);
  try {
    if (resolved === "telegram" && typeof WebApp?.openTelegramLink === "function" && WebApp.platform !== "unknown") {
      WebApp.openTelegramLink(url);
      return true;
    }
    if (typeof WebApp?.openLink === "function" && WebApp.platform !== "unknown") {
      WebApp.openLink(url);
      return true;
    }
  } catch {
    /* старый клиент — ниже обычное окно */
  }
  window.open(url, "_blank", "noopener,noreferrer");
  return true;
}
