import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchOwnerUserSummary, type OwnerIncomeGroup, type OwnerSignal } from "@/api/ownerUsers";
import { IncomeBreakdown } from "@/components/owner/IncomeBreakdown";
import { SignalList } from "@/components/owner/SignalList";
import { haptic } from "@/lib/haptics";
import { formatTonAmount } from "@/lib/upgradePreview";

/** Подпись 1–2 крупнейших источников: «Рефералы 80% · Задания 20%». */
export function topIncomeCaption(groups: Pick<OwnerIncomeGroup, "label" | "amount">[]): string {
  const rows = groups
    .map((g) => ({ label: g.label, n: Number(g.amount) }))
    .filter((g) => Number.isFinite(g.n) && g.n > 0)
    .sort((a, b) => b.n - a.n);
  const total = rows.reduce((s, g) => s + g.n, 0);
  if (!rows.length || total <= 0) return "Дохода пока нет";
  return rows
    .slice(0, 2)
    .map((g) => `${g.label} ${Math.round((g.n / total) * 100)}%`)
    .join(" · ");
}

/** Возраст аккаунта по дате регистрации. */
export function accountAgeLabel(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "возраст неизвестен";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "возраст неизвестен";
  const days = Math.max(0, Math.floor((now - t) / 86_400_000));
  if (days < 1) return "меньше суток";
  const n10 = days % 10;
  const n100 = days % 100;
  const word = n100 >= 11 && n100 <= 14 ? "дней" : n10 === 1 ? "день" : n10 >= 2 && n10 <= 4 ? "дня" : "дней";
  return `${days} ${word}`;
}

function warnSignals(signals: OwnerSignal[]): OwnerSignal[] {
  return signals.filter((s) => s.severity === "warn");
}

/**
 * Блок «Откуда деньги» в заявке Кассы. Только владелец.
 * Сводка грузится, когда карточка появляется в зоне видимости; кэш по user_id.
 * Ошибка загрузки не пробрасывается наружу — карточка заявки и кнопки остаются.
 */
export function KassaOriginBlock({ userId }: { userId: number }) {
  const root = useRef<HTMLElement>(null);
  const [visible, setVisible] = useState(() => typeof IntersectionObserver === "undefined");
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const el = root.current;
    if (!el || visible) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true);
          io.disconnect();
        }
      },
      { rootMargin: "160px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [visible]);

  const q = useQuery({
    queryKey: ["owner", "users", userId, "summary"],
    queryFn: () => fetchOwnerUserSummary(userId),
    enabled: visible && Number.isFinite(userId),
    staleTime: 60_000,
    retry: false,
  });

  const summary = q.data;
  const warns = summary ? warnSignals(summary.signals) : [];
  const mismatch = !!summary?.reconciliation.mismatch;

  return (
    <section
      ref={root}
      className="ko-origin"
      data-testid={`kassa-origin-${userId}`}
      aria-label="Откуда деньги"
    >
      <button
        type="button"
        className="ko-head"
        aria-expanded={open}
        onClick={() => {
          haptic.tap();
          setOpen((v) => !v);
        }}
      >
        <span className="ko-title">Откуда деньги</span>
        <span className="ko-toggle">{open ? "Свернуть" : "Подробнее"}</span>
      </button>

      {mismatch && summary ? (
        <p className="ou-recon bad" role="alert">
          Баланс расходится с журналом на {formatTonAmount(summary.reconciliation.difference)} TON
        </p>
      ) : null}

      {q.isError ? (
        <p className="ko-err" role="status">
          Не удалось загрузить источники дохода
        </p>
      ) : null}

      {!visible || (q.isLoading && !summary) ? (
        q.isError ? null : <p className="ou-note">Загрузка источников…</p>
      ) : null}

      {summary ? (
        open ? (
          <>
            <IncomeBreakdown groups={summary.income.groups} />
            <SignalList signals={summary.signals} />
          </>
        ) : (
          <>
            <IncomeBreakdown groups={summary.income.groups} compact />
            <p className="ko-caption">{topIncomeCaption(summary.income.groups)}</p>
            {warns.length === 0 ? (
              <p className="ou-note">Сигналов нет</p>
            ) : (
              <ul className="ko-warns">
                {warns.slice(0, 3).map((s) => (
                  <li key={s.code} className="ko-warn">
                    {s.text}
                  </li>
                ))}
              </ul>
            )}
          </>
        )
      ) : null}

      {summary ? (
        <p className="ko-age">Аккаунту {accountAgeLabel(summary.user.created_at)}</p>
      ) : null}

      <Link
        to={`/owner/users/${userId}`}
        className="ko-card-link"
        onClick={() => haptic.tap()}
      >
        Карточка игрока
      </Link>
    </section>
  );
}
