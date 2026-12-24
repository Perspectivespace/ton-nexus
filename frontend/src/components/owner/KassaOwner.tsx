import { useState } from "react";
import { Link } from "react-router-dom";
import { useOwnerKassa, useOwnerKassaRefresh, type KassaPeriod } from "@/api/hooks";
import { IconChevron, IconOut, IconRefresh } from "@/components/icons";
import {
  Button,
  ErrorPanel,
  List,
  ListRow,
  LoadingPanel,
  Panel,
  SectionLabel,
  StatTile,
  StatusPill,
  Tabs,
} from "@/components/ui";
import { haptic } from "@/lib/haptics";

const PERIODS: { value: KassaPeriod; label: string }[] = [
  { value: "today", label: "Сегодня" },
  { value: "7d", label: "7 дней" },
  { value: "30d", label: "30 дней" },
  { value: "all", label: "Всё" },
];

const PERIOD_SUB: Record<KassaPeriod, string> = {
  today: "сегодня с 00:00 МСК",
  "7d": "за 7 дней (МСК)",
  "30d": "за 30 дней (МСК)",
  all: "за всё время",
};

function fmtTon(raw: string | null | undefined, { signed = false }: { signed?: boolean } = {}): string {
  if (raw == null) return "—";
  const n = Number(raw);
  if (!Number.isFinite(n)) return raw;
  const abs = Math.abs(n);
  const digits = abs >= 100 ? 2 : abs >= 1 ? 3 : 4;
  const fixed = abs.toFixed(digits).replace(/\.?0+$/, "");
  const body = fixed === "" ? "0" : fixed;
  if (n < 0) return `−${body} TON`;
  if (signed && n > 0) return `+${body} TON`;
  return `${body} TON`;
}

function fmtMskTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return (
    new Intl.DateTimeFormat("ru-RU", {
      timeZone: "Europe/Moscow",
      hour: "2-digit",
      minute: "2-digit",
    }).format(d) + " МСК"
  );
}

function KvRow({
  label,
  value,
  tone,
  strong,
}: {
  label: string;
  value: string;
  tone?: "ok" | "warn" | "bad" | "dim";
  strong?: boolean;
}) {
  return (
    <div className={`ks-row${strong ? " ks-row-strong" : ""}`}>
      <span className="ks-k">{label}</span>
      <span className={`ks-v${tone ? ` ks-${tone}` : ""}`}>{value}</span>
    </div>
  );
}

/**
 * Дашборд «Касса» — вкладка «Сводка» в кабинете владельца (только владелец, только русский).
 * Показывает резерв к ориентиру 110% (без блокировки), деньги и сверку с блокчейном через toncenter,
 * доход проекта и выплаты игрокам за период, текущие обязательства и очереди.
 */
export function KassaOwner() {
  const [period, setPeriod] = useState<KassaPeriod>("7d");
  const { data, isLoading, error } = useOwnerKassa(period);
  const refresh = useOwnerKassaRefresh();

  const handleRefresh = () => {
    haptic.tap();
    refresh.mutate(period);
  };

  return (
    <div className="space-y-4">
      <div className="ks-toolbar">
        <Tabs
          kind="blocks"
          label="Период сводки"
          items={PERIODS}
          value={period}
          onChange={(v) => {
            haptic.tap();
            setPeriod(v);
          }}
        />
        <div className="ks-refresh-row">
          <Button
            kind="ghost"
            className="ks-refresh-btn"
            disabled={refresh.isPending || isLoading}
            onClick={handleRefresh}
          >
            <IconRefresh size={15} />
            <span>{refresh.isPending ? "Обновляю…" : "Обновить балансы"}</span>
          </Button>
        </div>
      </div>

      {isLoading && <LoadingPanel label="Загрузка сводки Кассы…" />}
      {error && !data && <ErrorPanel message="Не удалось загрузить сводку Кассы" />}

      {data && (
        <>
          {/* 1. Резерв к ориентиру 110% */}
          <ReserveCard data={data} />

          {/* 2. Деньги и сверка с блокчейном */}
          <div className="space-y-2.5">
            <div className="ow-sec-head">
              <SectionLabel>Деньги</SectionLabel>
              <Link
                to="/owner-guide#money"
                state={{ back: "/owner?tab=summary" }}
                className="ow-guide-link"
                onClick={() => haptic.tap()}
              >
                Подробнее в гиде <IconChevron size={13} className="chev" />
              </Link>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <StatTile
                label="Пополнения"
                value={fmtTon(data.money.deposits_ton)}
                sub={PERIOD_SUB[period]}
              />
              <StatTile
                label="Выплачено выводов"
                value={fmtTon(data.money.withdrawals_paid_ton)}
                sub={PERIOD_SUB[period]}
              />
            </div>
            <StatTile
              label="Чистый поток"
              value={fmtTon(data.money.net_flow_ton, { signed: true })}
              sub={`пополнения − выплаты · ${PERIOD_SUB[period]}`}
              state={Number(data.money.net_flow_ton) >= 0 ? "focus" : undefined}
            />

            <Panel className="p-4 space-y-2">
              <div className="ks-head-row">
                <span className="ks-panel-title">Сверка с блокчейном</span>
                <StatusPill
                  tone={
                    data.money.onchain.status === "ok"
                      ? "ok"
                      : data.money.onchain.status === "unconfigured"
                        ? "neutral"
                        : "warn"
                  }
                >
                  {data.money.onchain.status === "ok"
                    ? data.money.onchain.network === "testnet"
                      ? "testnet"
                      : "toncenter"
                    : data.money.onchain.status === "unconfigured"
                      ? "не настроено"
                      : "нет ответа"}
                </StatusPill>
              </div>

              <KvRow
                label="Остаток по учёту БД"
                value={fmtTon(data.money.internal_balance_ton)}
              />

              {data.money.onchain.status === "ok" ? (
                <>
                  {data.money.onchain.wallets.map((w) => (
                    <KvRow
                      key={w.key}
                      label={w.label}
                      value={fmtTon(w.balance_ton)}
                      tone="dim"
                    />
                  ))}
                  <KvRow
                    label="Всего в блокчейне"
                    value={fmtTon(data.money.onchain_balance_ton)}
                    strong
                  />
                  <KvRow
                    label="Расхождение (сеть − БД)"
                    value={fmtTon(data.money.diff_ton, { signed: true })}
                    tone={
                      Number(data.money.diff_ton ?? 0) >= 0
                        ? "ok"
                        : "bad"
                    }
                    strong
                  />
                  {data.money.onchain.fetched_at && (
                    <p className="ks-note">
                      Обновлено в {fmtMskTime(data.money.onchain.fetched_at)}
                      {data.money.onchain.cached ? " · кэш 60 с" : " · свежие данные"}
                    </p>
                  )}
                </>
              ) : (
                <p className="ks-fallback">
                  {data.money.onchain.note ||
                    "Баланс кошельков из блокчейна сейчас недоступен. Показаны расчётные данные по БД."}
                </p>
              )}
            </Panel>
          </div>

          {/* 3. Доход проекта и выплаты игрокам */}
          <div className="space-y-2.5">
            <SectionLabel>Экономика · {PERIOD_SUB[period]}</SectionLabel>
            <StatTile
              label="Доход минус выплаты"
              value={fmtTon(data.net_economy_ton, { signed: true })}
              sub={`доход ${fmtTon(data.income.total_ton)} · выплаты ${fmtTon(data.payouts.total_ton)}`}
              state={Number(data.net_economy_ton) >= 0 ? "focus" : "blocked"}
            />

            <Panel className="p-4 space-y-1.5">
              <div className="ks-head-row">
                <span className="ks-panel-title">Доход проекта</span>
                <span className="ks-v ks-ok">{fmtTon(data.income.total_ton)}</span>
              </div>
              <KvRow label="Комиссии заданий" value={fmtTon(data.income.task_commissions_ton)} />
              <KvRow label="Партнёрские услуги" value={fmtTon(data.income.partner_fees_ton)} />
              <KvRow label="Реклама в городе" value={fmtTon(data.income.city_ads_ton)} />
              <KvRow label="Комиссия Арены" value={fmtTon(data.income.arena_commission_ton)} />
              <KvRow label="Усиления майнера" value={fmtTon(data.income.upgrade_burn_ton)} />
            </Panel>

            <Panel className="p-4 space-y-1.5">
              <div className="ks-head-row">
                <span className="ks-panel-title">Выплаты игрокам</span>
                <span className="ks-v ks-warn">{fmtTon(data.payouts.total_ton)}</span>
              </div>
              <KvRow label="Майнер" value={fmtTon(data.payouts.miner_ton)} />
              <KvRow label="Ежедневная отметка" value={fmtTon(data.payouts.daily_ton)} />
              <KvRow label="Колесо удачи" value={fmtTon(data.payouts.prize_wheel_ton)} />
              <KvRow label="Промокоды и секретный код" value={fmtTon(data.payouts.promo_ton)} />
              <KvRow label="Достижения" value={fmtTon(data.payouts.achievement_ton)} />
              <KvRow label="Призы «Башни»" value={fmtTon(data.payouts.tower_prize_ton)} />
              <KvRow label="Задания за счёт платформы" value={fmtTon(data.payouts.platform_tasks_ton)} />
            </Panel>
          </div>

          {/* 4. Обязательства (текущий снимок) */}
          <div className="space-y-2.5">
            <SectionLabel>Обязательства (сейчас)</SectionLabel>
            <Panel className="p-4 space-y-1.5">
              <div className="ks-head-row">
                <span className="ks-panel-title">Всего перед игроками</span>
                <span className="ks-v">{fmtTon(data.liabilities.total_ton)}</span>
              </div>
              <KvRow label="Балансы игроков" value={fmtTon(data.liabilities.user_balances_ton)} />
              <KvRow label="Холд выводов" value={fmtTon(data.liabilities.withdraw_holds_ton)} />
              <KvRow label="Бюджеты заданий (эскроу)" value={fmtTon(data.liabilities.task_escrow_ton)} />
              <KvRow label="Ставки Арены" value={fmtTon(data.liabilities.arena_holds_ton)} />
              <KvRow label="Удержание рекламы" value={fmtTon(data.liabilities.city_ads_holds_ton)} />
              <KvRow label="Несданный майнер" value={fmtTon(data.liabilities.miner_pending_ton)} />
              <KvRow label="Достижения на проверке" value={fmtTon(data.liabilities.achievements_pending_ton)} />
              <KvRow label="Невыплаченные призы «Башни»" value={fmtTon(data.liabilities.tower_prizes_unpaid_ton)} />
            </Panel>
          </div>

          {/* 5. Очереди в Кассе */}
          <div className="space-y-2.5">
            <SectionLabel>Очереди в Кассе</SectionLabel>
            <List>
              <ListRow
                to="/withdraws"
                icon={<IconOut size={20} />}
                title="Заявки на вывод"
                sub={
                  data.queues.withdraw_pending_count > 0
                    ? `${data.queues.withdraw_pending_count} шт · ${fmtTon(data.queues.withdraw_pending_ton)}${
                        data.queues.withdraw_large_count > 0
                          ? ` · крупных: ${data.queues.withdraw_large_count}`
                          : ""
                      }`
                    : "Очередь пуста"
                }
                trailing={
                  data.queues.withdraw_pending_count > 0 ? (
                    <StatusPill tone={data.queues.withdraw_large_count > 0 ? "warn" : "ok"}>
                      {data.queues.withdraw_pending_count}
                    </StatusPill>
                  ) : null
                }
              />
              <ListRow
                to="/withdraws"
                icon={<IconRefresh size={20} />}
                title="Незачисленные пополнения"
                sub={
                  data.queues.deposits_unmatched_count > 0
                    ? `${data.queues.deposits_unmatched_count} шт · ${fmtTon(data.queues.deposits_unmatched_ton)}`
                    : "Все переводы зачислены"
                }
                trailing={
                  data.queues.deposits_unmatched_count > 0 ? (
                    <StatusPill tone="warn">{data.queues.deposits_unmatched_count}</StatusPill>
                  ) : null
                }
              />
            </List>
          </div>
        </>
      )}
    </div>
  );
}

function ReserveCard({ data }: { data: NonNullable<ReturnType<typeof useOwnerKassa>["data"]> }) {
  const { reserve } = data;
  const pillTone =
    reserve.status === "ok"
      ? "ok"
      : reserve.status === "warn"
        ? "warn"
        : reserve.status === "low"
          ? "danger"
          : "neutral";
  const pillLabel =
    reserve.status === "ok"
      ? "≥ 110% · в норме"
      : reserve.status === "warn"
        ? "100–110% · ниже цели"
        : reserve.status === "low"
          ? "< 100% · дефицит"
          : "Обязательств нет";

  // Шкала полосы от 0% до 150%, отметка 110% на 73.3% ширины
  const maxScale = 150;
  const fillPct =
    reserve.ratio_pct == null
      ? 0
      : Math.max(0, Math.min(100, (reserve.ratio_pct / maxScale) * 100));
  const targetPctPos = (reserve.target_pct / maxScale) * 100;

  return (
    <Panel className="ks-reserve p-4 space-y-3">
      <div className="ks-head-row">
        <div>
          <p className="ks-eyebrow">Резерв к ориентиру {reserve.target_pct}%</p>
          <p className="ks-big-num">
            {reserve.ratio_pct == null ? "—" : `${reserve.ratio_pct.toFixed(1)}%`}
          </p>
        </div>
        <StatusPill tone={pillTone}>{pillLabel}</StatusPill>
      </div>

      <div className="ks-bar-wrap" aria-label="Шкала резерва">
        <div
          className={`ks-bar-fill ks-bar-${reserve.status}`}
          style={{ width: `${fillPct}%` }}
        />
        <div
          className="ks-bar-mark"
          style={{ left: `${targetPctPos}%` }}
          title={`Ориентир ${reserve.target_pct}%`}
        />
      </div>

      <div className="ks-reserve-meta">
        <span>
          База:{" "}
          <strong>
            {reserve.source === "onchain" ? "блокчейн (toncenter)" : "учёт БД (запасной расчёт)"}
          </strong>
        </span>
        <span>
          {fmtTon(reserve.base_ton)} / {fmtTon(reserve.liabilities_ton)}
        </span>
      </div>
      <p className="ks-note">
        Ориентир {reserve.target_pct}% только для контроля, выплаты и операции не блокируются.
      </p>
    </Panel>
  );
}
