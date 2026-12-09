import type { StaffWithdrawOut } from "@/api/hooks";
import { ton as tonAmount } from "@/lib/kassaReview";
import { dateRu, recentLine, walletChangesText, walletCheck } from "@/lib/kassaReview";

/** Адрес переносится только между кусками по 6 знаков, чтобы в конце строки не оставался один символ */
function chunked(addr: string | null | undefined) {
  const parts = String(addr ?? "").match(/.{1,6}/g) ?? [];
  return parts.map((c, i) => (
    <span key={i}>
      {i > 0 ? <wbr /> : null}
      {c}
    </span>
  ));
}

function when(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleString("ru-RU", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

/** Сведения для ручной проверки крупной заявки: адрес и привязанный кошелёк, смена кошелька, прошлые заявки игрока */
export function KassaReviewInfo({ item }: { item: StaffWithdrawOut }) {
  const check = walletCheck(item);
  const changes = walletChangesText(item.wallet_changes);
  const recent = item.recent_withdrawals ?? [];
  const since = dateRu(item.user_created_at);
  return (
    <div className="grid gap-3 text-[13px] leading-snug" data-testid={`review-info-${item.id}`}>
      <div>
        <p className="ui-label">Сумма</p>
        <p className="mt-0.5 font-mono text-[15px] text-[var(--text)]">{tonAmount(item.amount)} TON</p>
      </div>
      <div>
        <p className="ui-label">Адрес заявки</p>
        <p className="mono mt-0.5 break-all text-[12px] text-[var(--text)]">{chunked(item.wallet_address)}</p>
      </div>
      <div
        className={`border p-3 ${
          check.tone === "ok"
            ? "border-[var(--ok)] bg-[var(--ok-soft)] text-[var(--ok)]"
            : "border-[var(--amber)] bg-[var(--amber-soft)] text-[var(--amber)]"
        }`}
      >
        <p>{check.text}</p>
        {item.linked_wallet_matches === false && item.linked_wallet_address ? (
          <p className="mono mt-1 break-all text-[12px]">{chunked(item.linked_wallet_address)}</p>
        ) : null}
        {changes ? <p className="mt-1">{changes}</p> : null}
      </div>
      <div>
        <p className="ui-label">Прошлые заявки игрока</p>
        {recent.length === 0 ? (
          <p className="mt-0.5 text-[var(--text-2)]">Других заявок на вывод у игрока не было</p>
        ) : (
          <ul className="mt-1 grid gap-1">
            {recent.map((r) => (
              <li key={r.id} className="font-mono text-[12px] text-[var(--text)]">
                {recentLine(r, when)}
              </li>
            ))}
          </ul>
        )}
        {since ? <p className="mt-1 text-[12px] text-[var(--text-dim)]">В приложении с {since}</p> : null}
      </div>
    </div>
  );
}
