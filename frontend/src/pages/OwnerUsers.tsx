import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchOwnerUsers, ownerDisplayName, type OwnerUserRow } from "@/api/ownerUsers";
import { useMe } from "@/api/hooks";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { Button, EmptyPanel, ErrorPanel, LoadingPanel, Panel } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { formatTonAmount } from "@/lib/upgradePreview";
import "@/styles/owner-users.css";

const SORTS = [
  { value: "default", label: "С заявкой сверху" },
  { value: "balance", label: "Баланс" },
  { value: "created_at", label: "Регистрация" },
  { value: "income", label: "Доход" },
  { value: "withdrawn", label: "Выведено" },
] as const;

const PAGE = 30;

function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

export function OwnerUsersView({
  allowed,
  loading,
  rows,
  total,
  error,
  q,
  sort,
  openOnly,
  signalsOnly,
  loadingMore,
  hasMore,
  onQuery,
  onSort,
  onOpenOnly,
  onSignalsOnly,
  onMore,
}: {
  allowed: boolean;
  loading: boolean;
  rows: OwnerUserRow[];
  total: number;
  error: boolean;
  q: string;
  sort: string;
  openOnly: boolean;
  signalsOnly: boolean;
  loadingMore: boolean;
  hasMore: boolean;
  onQuery: (v: string) => void;
  onSort: (v: string) => void;
  onOpenOnly: (v: boolean) => void;
  onSignalsOnly: (v: boolean) => void;
  onMore: () => void;
}) {
  if (loading && !allowed) return <LoadingPanel label="Проверка доступа…" />;
  if (!allowed) {
    return (
      <OwnerShell title="Нет доступа" back="/wallet">
        <ErrorPanel message="Раздел «Игроки» открыт только владельцу." />
      </OwnerShell>
    );
  }
  return (
    <OwnerShell eyebrow="Кабинет владельца" title="Игроки" back="/owner">
      <div className="ou-tools">
        <input
          className="ui-input ou-search"
          value={q}
          onChange={(e) => onQuery(e.target.value)}
          placeholder="Поиск: @username, имя или id"
          aria-label="Поиск игроков"
        />
        <div className="ou-sorts" role="group" aria-label="Сортировка">
          {SORTS.map((s) => (
            <button
              key={s.value}
              type="button"
              className={`ou-sort${sort === s.value ? " on" : ""}`}
              onClick={() => {
                haptic.tap();
                onSort(s.value);
              }}
            >
              {s.label}
            </button>
          ))}
        </div>
        <div className="ou-chips">
          <button
            type="button"
            className={`ou-chip${openOnly ? " on" : ""}`}
            aria-pressed={openOnly}
            onClick={() => {
              haptic.tap();
              onOpenOnly(!openOnly);
            }}
          >
            Есть заявка
          </button>
          <button
            type="button"
            className={`ou-chip${signalsOnly ? " on" : ""}`}
            aria-pressed={signalsOnly}
            onClick={() => {
              haptic.tap();
              onSignalsOnly(!signalsOnly);
            }}
          >
            Есть сигналы
          </button>
        </div>
      </div>
      {loading && !rows.length && <LoadingPanel label="Загрузка игроков…" />}
      {error && <ErrorPanel message="Не удалось загрузить список игроков" />}
      {!error && !loading && !rows.length && (
        <EmptyPanel title="Игроков нет" body="По этому поиску и фильтрам никого не нашлось." />
      )}
      {!!rows.length && (
        <Panel className="ui-list">
          {rows.map((u) => (
            <Link key={u.id} to={`/owner/users/${u.id}`} className="ou-row" onClick={() => haptic.tap()}>
              <div className="ou-row-top">
                <span className="ou-who">
                  <span className="ou-name">{ownerDisplayName(u)}</span>
                  <span className="ou-reg">{when(u.created_at)}</span>
                </span>
                {u.warn_signal_count > 0 ? (
                  <span className="ou-badge" title="Предупреждения">
                    {u.warn_signal_count}
                  </span>
                ) : null}
              </div>
              <div className="ou-metrics ou-metrics-compact">
                <span className="ou-metric">Баланс<b>{formatTonAmount(u.balance)} TON</b></span>
                <span className="ou-metric">Доход<b>{formatTonAmount(u.income_total)} TON</b></span>
                <span className="ou-metric">Выведено<b>{formatTonAmount(u.withdrawn_total)} TON</b></span>
                <span className={`ou-metric${u.open_withdraw_amount ? " hot" : ""}`}>
                  Заявка<b>{u.open_withdraw_amount ? `${formatTonAmount(u.open_withdraw_amount)} TON` : "нет"}</b>
                </span>
                <span className="ou-metric">Пригласил<b>{u.invitee_count}</b></span>
              </div>
            </Link>
          ))}
        </Panel>
      )}
      {hasMore && (
        <Button kind="secondary" block className="ou-more" disabled={loadingMore} onClick={onMore}>
          {loadingMore ? "Загрузка…" : `Ещё · ${rows.length} из ${total}`}
        </Button>
      )}
    </OwnerShell>
  );
}

export function OwnerUsers() {
  const { data: me, isLoading: meLoading } = useMe();
  const allowed = !!me?.is_owner;
  const [rawQ, setRawQ] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("default");
  const [openOnly, setOpenOnly] = useState(false);
  const [signalsOnly, setSignalsOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [acc, setAcc] = useState<OwnerUserRow[]>([]);

  useEffect(() => {
    const t = window.setTimeout(() => setQ(rawQ.trim()), 300);
    return () => window.clearTimeout(t);
  }, [rawQ]);

  useEffect(() => {
    setOffset(0);
    setAcc([]);
  }, [q, sort, openOnly, signalsOnly]);

  const query = useMemo(
    () => ({
      q: q || undefined,
      sort,
      has_open_withdraw: openOnly || undefined,
      has_signals: signalsOnly || undefined,
      offset,
      limit: PAGE,
    }),
    [q, sort, openOnly, signalsOnly, offset],
  );

  const list = useQuery({
    queryKey: ["owner", "users", query],
    queryFn: () => fetchOwnerUsers(query),
    enabled: allowed,
    retry: false,
  });

  useEffect(() => {
    if (!list.data) return;
    setAcc((prev) => (offset === 0 ? list.data.items : [...prev, ...list.data.items]));
  }, [list.data, offset]);

  const rows = acc.length ? acc : list.data?.items ?? [];
  const total = list.data?.total ?? 0;

  return (
    <OwnerUsersView
      allowed={allowed}
      loading={meLoading || (allowed && list.isLoading && offset === 0)}
      rows={rows}
      total={total}
      error={allowed && list.isError}
      q={rawQ}
      sort={sort}
      openOnly={openOnly}
      signalsOnly={signalsOnly}
      loadingMore={list.isFetching && offset > 0}
      hasMore={rows.length < total}
      onQuery={setRawQ}
      onSort={setSort}
      onOpenOnly={setOpenOnly}
      onSignalsOnly={setSignalsOnly}
      onMore={() => setOffset(rows.length)}
    />
  );
}
