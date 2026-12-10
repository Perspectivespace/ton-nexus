import type { RecentWithdraw, StaffWithdrawOut } from "@/api/hooks";

/** «1.500000000» → «1.5» */
export function ton(a: string | null | undefined) {
  const s = String(a ?? "0");
  return s.includes(".") ? s.replace(/0+$/, "").replace(/\.$/, "") : s;
}

export const REVIEW_BADGE = "Крупная · проверь вручную";

/** Метка на карточке: порог текущий (сервер считает по нему при показе очереди) */
export function reviewBadgeText(item: Pick<StaffWithdrawOut, "review_threshold_ton">) {
  const th = Number(item.review_threshold_ton ?? 0);
  return th > 0 ? `${REVIEW_BADGE} · от ${ton(item.review_threshold_ton)} TON` : REVIEW_BADGE;
}

export function reviewCount(list: ReadonlyArray<Pick<StaffWithdrawOut, "needs_review">>) {
  return list.filter((x) => x.needs_review).length;
}

export type WalletCheck = { tone: "ok" | "warn"; text: string };

/** Совпадает ли адрес заявки с кошельком, привязанным у игрока сейчас */
export function walletCheck(item: Pick<StaffWithdrawOut, "linked_wallet_matches">): WalletCheck {
  if (item.linked_wallet_matches === true) return { tone: "ok", text: "Адрес заявки совпадает с привязанным кошельком игрока" };
  if (item.linked_wallet_matches === false) return { tone: "warn", text: "Игрок сменил кошелёк: сейчас у него привязан другой" };
  return { tone: "warn", text: "Сейчас у игрока нет привязанного кошелька" };
}

const STATUS_RU: Record<string, string> = {
  pending: "в холде",
  sending: "отправляется",
  paid: "выплачена",
  rejected: "отклонена",
};

export function statusRu(status: string) {
  return STATUS_RU[status] ?? status;
}

export function recentLine(r: RecentWithdraw, when: (iso: string) => string) {
  return `#${r.id} · ${ton(r.amount)} TON · ${statusRu(r.status)} · ${when(r.created_at)}`;
}

/** «Кошелёк меняли: 2 раза» — только если меняли */
export function walletChangesText(n: number | undefined) {
  if (!n) return null;
  const mod10 = n % 10;
  const mod100 = n % 100;
  const word = mod10 === 1 && mod100 !== 11 ? "раз" : mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14) ? "раза" : "раз";
  return `Кошелёк отвязывали или меняли: ${n} ${word}`;
}

export function dateRu(iso: string | null | undefined) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("ru-RU", { day: "2-digit", month: "short", year: "numeric" });
}
