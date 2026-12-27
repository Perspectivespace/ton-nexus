import { WebApp } from "@/lib/telegram";

const REF_RE = /^ref_[1-9][0-9]*$/;

/** Код приглашения ref_<id> или null, если строка другого вида. */
export function parseReferralCode(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const value = raw.trim();
  return REF_RE.test(value) ? value : null;
}

/**
 * Код из start_param Mini App или из query кнопки бота (?ref= / ?ref_code=).
 * Районы и прочие start_param сюда не попадают.
 */
export function getReferralCode(): string | null {
  try {
    const fromStart = parseReferralCode(WebApp?.initDataUnsafe?.start_param ?? null);
    if (fromStart) return fromStart;
  } catch {
    /* вне Telegram */
  }
  try {
    const q = new URLSearchParams(window.location.search);
    return parseReferralCode(q.get("ref") ?? q.get("ref_code") ?? q.get("tgWebAppStartParam"));
  } catch {
    return null;
  }
}
