/**
 * «Гид владельца»: главы, оглавление и подстановка текущих значений настроек.
 *
 * Числа в тексте не записаны: в строках стоят метки вида {w.min}, {miner.rate}, {daily.ton}.
 * Их заполняет `fillGuide` из ответа `GET /api/v1/owner-guide` (владелец и админы). Пока ответа нет
 * или он не пришёл, на месте числа стоит «…», запасных чисел нет.
 */

export type GuideFacts = {
  deposit: { enabled: boolean; min_ton: string };
  payout: { enabled: boolean };
  withdraw: {
    min_ton: string;
    max_per_request_ton: string;
    daily_per_user_ton: string;
    cooldown_hours: number;
    linked_wallet_only: boolean;
    review_threshold_ton: string;
    mode: "manual" | "auto";
    alerts_enabled: boolean;
    alert_threshold_ton: string;
  };
  miner: { ton_per_hour: string };
  daily: Record<string, { ton: string; xp: number; focus: number }>;
  /** все настройки кабинета владельца без адресов кошельков */
  settings?: Record<string, unknown>;
};

export const UNKNOWN = "…";

/** «0.00013889» → «0,00013889»; нечисло — как есть */
export function ruNum(v: string | number | null | undefined): string {
  if (v == null || v === "") return UNKNOWN;
  const s = String(v).trim();
  if (!/^-?\d+(\.\d+)?$/.test(s)) return UNKNOWN;
  const [i, f] = s.split(".");
  const frac = f ? f.replace(/0+$/, "") : "";
  return frac ? `${i},${frac}` : i;
}


/** Неотрицательная десятичная строка × целое, точно (в нанотонах), результат строкой */
export function mulTon(v: string | number | null | undefined, k: number): string {
  const s = String(v ?? "").trim();
  if (!/^\d+(\.\d{1,9})?$/.test(s)) return UNKNOWN;
  const [i, f = ""] = s.split(".");
  const nano = BigInt(i) * 1_000_000_000n + BigInt(f.padEnd(9, "0"));
  const r = nano * BigInt(k);
  const frac = (r % 1_000_000_000n).toString().padStart(9, "0").replace(/0+$/, "");
  return ruNum(frac ? `${r / 1_000_000_000n}.${frac}` : `${r / 1_000_000_000n}`);
}

/** Округление русской записи числа до `digits` знаков после запятой (половина вверх), без хвостовых нулей */
export function roundTon(v: string, digits: number): string {
  if (v === UNKNOWN) return v;
  const [i, f = ""] = v.split(",");
  if (f.length <= digits) return v;
  let scaled = BigInt(i) * 10n ** BigInt(digits) + BigInt(f.slice(0, digits));
  if (Number(f[digits]) >= 5) scaled += 1n;
  const unit = 10n ** BigInt(digits);
  const frac = (scaled % unit).toString().padStart(digits, "0").replace(/0+$/, "");
  return frac ? `${scaled / unit},${frac}` : `${scaled / unit}`;
}

/** Сумма неотрицательных десятичных строк, точно */
function sumTon(list: string[]): string {
  let nano = 0n;
  for (const v of list) {
    const s = String(v ?? "").trim();
    if (!/^\d+(\.\d{1,9})?$/.test(s)) return UNKNOWN;
    const [i, f = ""] = s.split(".");
    nano += BigInt(i) * 1_000_000_000n + BigInt(f.padEnd(9, "0"));
  }
  return mulTon(`${nano / 1_000_000_000n}.${(nano % 1_000_000_000n).toString().padStart(9, "0")}`, 1);
}

const num = (v: unknown) => (typeof v === "number" || typeof v === "string" ? Number(v) : NaN);
const onOff = (v: unknown, on: string, off: string) => (v ? on : off);

/** Значения для меток. Без данных все метки дают «…». */
export function guideVars(f: GuideFacts | null | undefined): Record<string, string> {
  if (!f) return {};
  const w = f.withdraw ?? ({} as GuideFacts["withdraw"]);
  const maxReq = num(w.max_per_request_ton);
  const daily = num(w.daily_per_user_ton);
  // эффективный максимум за заявку: меньшее из «максимум за заявку» и «в сутки на игрока» (0 — лимит выключен)
  const caps = [maxReq, daily].filter((x) => Number.isFinite(x) && x > 0);
  const eff = caps.length ? Math.min(...caps) : 0;
  const days = f.daily ?? {};
  const dayTons = Object.keys(days)
    .sort()
    .map((k) => String(days[k]?.ton ?? ""));
  const rate = f.miner?.ton_per_hour;
  const thr = num(w.review_threshold_ton);
  const hours = num(w.cooldown_hours);

  return {
    "dep.min": ruNum(f.deposit?.min_ton),
    "dep.state": onOff(f.deposit?.enabled, "включено", "выключено"),
    "pay.state": onOff(f.payout?.enabled, "включены", "выключены"),
    "w.min": ruNum(w.min_ton),
    "w.max": maxReq > 0 ? `${ruNum(w.max_per_request_ton)} TON` : "без ограничения",
    "w.daily": daily > 0 ? `${ruNum(w.daily_per_user_ton)} TON` : "без ограничения",
    "w.eff": eff > 0 ? `${ruNum(String(eff))} TON` : "без ограничения",
    "w.cooldown": hours > 0 ? `${hours} ч` : "без паузы",
    "w.linked": onOff(w.linked_wallet_only, "включено", "выключено"),
    "w.review": thr > 0 ? `от ${ruNum(w.review_threshold_ton)} TON` : "выключена",
    "w.mode": w.mode === "auto" ? "«Автоматически»" : "«Вручную (Касса)»",
    "w.alertFrom": num(w.alert_threshold_ton) > 0 ? `от ${ruNum(w.alert_threshold_ton)} TON` : "обо всех заявках",
    "miner.rate": ruNum(f.miner?.ton_per_hour),
    "miner.month": roundTon(mulTon(rate, 24 * 30), 4),
    "daily.d1": days.day_1 ? ruNum(days.day_1.ton) : UNKNOWN,
    "daily.d7": days.day_7 ? ruNum(days.day_7.ton) : UNKNOWN,
    "daily.week": dayTons.length === 7 ? sumTon(dayTons) : UNKNOWN,
  };
}

const TOKEN = /\{([a-z]+\.[a-zA-Z0-9]+)\}/g;

/** Подставить значения меток; неизвестная метка или нет данных — «…» */
export function fillGuide(text: string, vars: Record<string, string>): string {
  return text.replace(TOKEN, (_, k: string) => vars[k] ?? UNKNOWN);
}

/** Все метки в тексте (для тестов) */
export function guideTokens(text: string): string[] {
  return [...text.matchAll(TOKEN)].map((m) => m[1]);
}
