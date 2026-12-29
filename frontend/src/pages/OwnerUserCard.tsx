import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import {
  fetchOwnerUserHistory,
  fetchOwnerUserSummary,
  ownerDisplayName,
  type OwnerHistoryItem,
  type OwnerUserSummary,
} from "@/api/ownerUsers";
import { useMe } from "@/api/hooks";
import { IncomeBreakdown } from "@/components/owner/IncomeBreakdown";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { SignalList } from "@/components/owner/SignalList";
import { Button, EmptyPanel, ErrorPanel, LoadingPanel, Panel, SectionLabel } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { formatTonAmount } from "@/lib/upgradePreview";
import { integrityTierRu } from "@/lib/integrityTier";
import "@/styles/owner-users.css";

function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

function HistoryRow({ item }: { item: OwnerHistoryItem }) {
  const credit = item.direction === "credit";
  const src = item.source;
  const label = src.path ? (
    <Link to={src.path} onClick={() => haptic.tap()}>
      {src.label}
    </Link>
  ) : (
    src.label
  );
  return (
    <article className="ou-hist-item">
      <div className="ou-hist-top">
        <span className="ou-hist-src">{item.group_label}</span>
        <span className={`ou-amt ${credit ? "in" : "out"}`}>
          {credit ? "+" : "−"}
          {formatTonAmount(item.amount)} TON
        </span>
      </div>
      <div className="ou-hist-src">{label}</div>
      <div className="ou-hist-time">
        {when(item.created_at)} · после {formatTonAmount(item.balance_after)} TON
      </div>
    </article>
  );
}

export function OwnerUserCardView({
  allowed,
  loading,
  summary,
  error,
  history,
  historyError,
  historyLoading,
  hasMore,
  loadingMore,
  group,
  direction,
  onGroup,
  onDirection,
  onMore,
}: {
  allowed: boolean;
  loading: boolean;
  summary?: OwnerUserSummary;
  error: boolean;
  history: OwnerHistoryItem[];
  historyError: boolean;
  historyLoading: boolean;
  hasMore: boolean;
  loadingMore: boolean;
  group: string | null;
  direction: string | null;
  onGroup: (g: string | null) => void;
  onDirection: (d: string | null) => void;
  onMore: () => void;
}) {
  if (loading) return <LoadingPanel label="Проверка доступа…" />;
  if (!allowed) {
    return (
      <OwnerShell title="Нет доступа" back="/wallet">
        <ErrorPanel message="Карточка игрока открыта только владельцу." />
      </OwnerShell>
    );
  }
  if (error || !summary) {
    return (
      <OwnerShell eyebrow="Игроки" title="Карточка" back="/owner/users">
        <ErrorPanel message="Не удалось загрузить карточку игрока" />
      </OwnerShell>
    );
  }
  const u = summary.user;
  const inv = u.referred_by;
  const bal = u.balances[0]?.amount ?? summary.reconciliation.current;
  return (
    <OwnerShell eyebrow="Игроки" title="Карточка игрока" back="/owner/users">
      <Panel className="ou-head">
        <h2>{ownerDisplayName(u)}</h2>
        <p className="ou-note">#{u.id} · с {when(u.created_at)}</p>
        {inv ? (
          <p className="ou-note">
            Пригласил:{" "}
            <Link to={`/owner/users/${inv.id}`} onClick={() => haptic.tap()}>
              {ownerDisplayName(inv)}
            </Link>
          </p>
        ) : (
          <p className="ou-note">Пригласившего нет</p>
        )}
        <div className="ou-metrics">
          <span className="ou-metric">Баланс<b>{formatTonAmount(bal)} TON</b></span>
          <span className="ou-metric">Заявка<b>{u.has_open_withdraw ? "открыта" : "нет"}</b></span>
        </div>
      </Panel>

      <div className={`ou-recon ${summary.reconciliation.mismatch ? "bad" : "ok"}`}>
        {summary.reconciliation.mismatch
          ? `Баланс расходится с журналом на ${formatTonAmount(summary.reconciliation.difference)} TON`
          : "Баланс сходится с журналом"}
      </div>

      <section className="space-y-2">
        <SectionLabel>Откуда доход</SectionLabel>
        <Panel className="p-4">
          {summary.income.groups.length ? (
            <IncomeBreakdown groups={summary.income.groups} active={group} onSelect={onGroup} />
          ) : (
            <p className="ou-note">Начислений пока нет.</p>
          )}
        </Panel>
        <div className="ou-side">
          <div className="ou-metric">Расходы<b>{formatTonAmount(summary.income.expenses.amount)} TON · {summary.income.expenses.count}</b></div>
          <div className="ou-metric">Выводы<b>{formatTonAmount(summary.income.withdrawals.amount)} TON · {summary.income.withdrawals.count}</b></div>
        </div>
      </section>

      <section className="space-y-2">
        <SectionLabel>Сигналы</SectionLabel>
        <SignalList signals={summary.signals} />
      </section>

      <Panel className="ou-integrity">
        <SectionLabel>Честность</SectionLabel>
        <p className="score">{summary.integrity.score}</p>
        <p className="ou-note">
          {integrityTierRu(summary.integrity.tier)} · теневой режим
        </p>
      </Panel>

      <section className="space-y-2">
        <SectionLabel>История начислений</SectionLabel>
        <div className="ou-chips">
          <button type="button" className={`ou-chip${!direction ? " on" : ""}`} onClick={() => { haptic.tap(); onDirection(null); }}>
            Все
          </button>
          <button type="button" className={`ou-chip${direction === "credit" ? " on" : ""}`} onClick={() => { haptic.tap(); onDirection("credit"); }}>
            Приход
          </button>
          <button type="button" className={`ou-chip${direction === "debit" ? " on" : ""}`} onClick={() => { haptic.tap(); onDirection("debit"); }}>
            Расход
          </button>
        </div>
        {historyLoading && !history.length && <LoadingPanel label="Загрузка истории…" />}
        {historyError && <ErrorPanel message="Не удалось загрузить историю" />}
        {!historyLoading && !historyError && !history.length && (
          <EmptyPanel title="Записей нет" body="С этим фильтром журнал пуст." />
        )}
        <div className="ou-hist">
          {history.map((item) => (
            <HistoryRow key={item.id} item={item} />
          ))}
        </div>
        {hasMore && (
          <Button kind="secondary" block className="ou-more" disabled={loadingMore} onClick={onMore}>
            {loadingMore ? "Загрузка…" : "Ещё записи"}
          </Button>
        )}
      </section>
    </OwnerShell>
  );
}

export function OwnerUserCard() {
  const { id } = useParams();
  const userId = Number(id);
  const { data: me, isLoading: meLoading } = useMe();
  const allowed = !!me?.is_owner;
  const [group, setGroup] = useState<string | null>(null);
  const [direction, setDirection] = useState<string | null>(null);

  const summary = useQuery({
    queryKey: ["owner", "users", userId, "summary"],
    queryFn: () => fetchOwnerUserSummary(userId),
    enabled: allowed && Number.isFinite(userId),
    retry: false,
  });

  const hist = useInfiniteQuery({
    queryKey: ["owner", "users", userId, "history", group, direction],
    queryFn: ({ pageParam }) =>
      fetchOwnerUserHistory(userId, {
        group,
        direction,
        cursor: pageParam ?? undefined,
        limit: 30,
      }),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: allowed && Number.isFinite(userId),
    retry: false,
  });

  const items = useMemo(() => hist.data?.pages.flatMap((p) => p.items) ?? [], [hist.data]);

  return (
    <OwnerUserCardView
      allowed={allowed}
      loading={meLoading || (allowed && summary.isLoading)}
      summary={summary.data}
      error={allowed && (summary.isError || !Number.isFinite(userId))}
      history={items}
      historyError={hist.isError}
      historyLoading={hist.isLoading}
      hasMore={!!hist.hasNextPage}
      loadingMore={hist.isFetchingNextPage}
      group={group}
      direction={direction}
      onGroup={setGroup}
      onDirection={setDirection}
      onMore={() => void hist.fetchNextPage()}
    />
  );
}
