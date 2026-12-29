import { getInitData } from "@/lib/telegram";
import { getReferralCode } from "@/lib/referral";
import { getLang, t } from "@/i18n/core";
import { emitToast } from "@/components/ui/Toast";

const BASE = import.meta.env.VITE_API_BASE || "";

/** Полный адрес ресурса API (картинка в <img>): путь с сервера + VITE_API_BASE, если API на другом адресе. */
export const apiUrl = (path: string) => `${BASE}${path}`;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public retryAfter?: number
  ) {
    super(message);
  }
}

function parseRetryAfter(body: unknown, res: Response): number | undefined {
  if (body && typeof body === "object" && "retry_after" in body) {
    const n = Number((body as { retry_after?: unknown }).retry_after);
    if (Number.isFinite(n) && n > 0) return Math.max(1, Math.ceil(n));
  }
  const hdr = res.headers?.get?.("Retry-After");
  if (hdr) {
    const n = Number(hdr);
    if (Number.isFinite(n) && n > 0) return Math.max(1, Math.ceil(n));
  }
  return undefined;
}

function applyAuthHeaders(headers: Headers): void {
  const initData = getInitData();
  if (initData) headers.set("X-Telegram-Init-Data", initData);
  const ref = getReferralCode();
  if (ref) headers.set("X-Referral-Code", ref);
  headers.set("X-Lang", getLang()); // язык ответов сервера (ошибки) — текущий язык интерфейса
}

/** Сырой ответ nginx/прокси (413) нельзя показывать игроку. */
export function isPayloadTooLarge(status: number, message: string): boolean {
  if (status === 413) return true;
  return /request entity too large|payload too large/i.test(message);
}

export function humanizeApiMessage(status: number, message: string): string {
  if (isPayloadTooLarge(status, message)) return t("ui.fileTooLarge");
  return message;
}

async function rawError(res: Response): Promise<ApiError> {
  let detail = res.statusText;
  let body: unknown = null;
  try {
    body = await res.json();
    // detail бывает строкой или объектом ({code, message, ...}) — объект отдаём как JSON, его разбирает вызывающий
    const d = (body as { detail?: unknown })?.detail ?? body;
    detail = typeof d === "string" ? d || res.statusText : JSON.stringify(d);
  } catch {
    /* */
  }
  const retryAfter = res.status === 429 ? parseRetryAfter(body, res) : undefined;
  const msg = humanizeApiMessage(res.status, String(detail));
  if (res.status === 429 && msg === "rate_limited") {
    emitToast({ kind: "amber", title: t("ui.rateLimited", { s: retryAfter ?? 1 }) });
  }
  if (res.status === 503 && (msg === "city_paused" || (body && typeof body === "object" && (body as { detail?: unknown }).detail === "city_paused"))) {
    window.dispatchEvent(new Event("tn-city-paused"));
  }
  return new ApiError(res.status, msg, retryAfter);
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  applyAuthHeaders(headers);

  const res = await fetch(`${BASE}${path}`, { ...options, headers });
  if (!res.ok) throw await rawError(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Загрузка файла «как есть» (тело запроса — сами байты, Content-Type — тип файла). */
export async function apiUpload<T>(path: string, file: Blob): Promise<T> {
  const headers = new Headers();
  headers.set("Content-Type", file.type || "application/octet-stream");
  applyAuthHeaders(headers);
  const res = await fetch(`${BASE}${path}`, { method: "POST", body: file, headers });
  if (!res.ok) throw await rawError(res);
  return res.json() as Promise<T>;
}

/** Отправка формы multipart/form-data (поля + файл): Content-Type с границей ставит сам браузер. */
export async function apiForm<T>(path: string, form: FormData): Promise<T> {
  const headers = new Headers();
  applyAuthHeaders(headers);
  const res = await fetch(`${BASE}${path}`, { method: "POST", body: form, headers });
  if (!res.ok) throw await rawError(res);
  return res.json() as Promise<T>;
}

/** Закрытая картинка (только с заголовком авторизации) → Blob; в <img> её отдают через URL.createObjectURL. */
export async function apiBlob(path: string): Promise<Blob> {
  const headers = new Headers();
  applyAuthHeaders(headers);
  const res = await fetch(`${BASE}${path}`, { headers, cache: "no-store" });
  if (!res.ok) throw await rawError(res);
  return res.blob();
}
