import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useMe } from "@/api/hooks";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { Button, ErrorPanel, Field, LoadingPanel, Panel, SectionLabel, Tabs } from "@/components/ui";
import {
  DEFAULT_SCENARIO,
  computeEconomy,
  economyFromGuide,
  formatPct,
  formatTon,
  formatUsd,
  usdOf,
  type CalcEconomy,
  type CalcPeriod,
  type CalcScenario,
} from "@/lib/economyCalc";
import type { GuideFacts } from "@/lib/ownerGuide";
import { haptic } from "@/lib/haptics";
import "@/styles/owner-calc.css";

type PeriodKey = "day" | "month";

const PERIODS: { value: PeriodKey; label: string }[] = [
  { value: "day", label: "За день" },
  { value: "month", label: "За 30 дней" },
];

const STATUS_RU: Record<CalcPeriod["status"], string> = {
  ok: "Выше ориентира 110%",
  edge: "На грани: доход покрывает выплаты",
  loss: "Минус: выплаты больше дохода",
  idle: "Нет потоков",
};

function parseNum(raw: string): number {
  const n = Number(raw.trim().replace(",", "."));
  return Number.isFinite(n) ? n : 0;
}

function NumField({
  label,
  unit,
  value,
  min,
  max,
  step,
  slider,
  onChange,
}: {
  label: string;
  unit?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  slider?: boolean;
  onChange: (n: number) => void;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => {
    setText(String(value));
  }, [value]);
  const commit = (raw: string) => {
    setText(raw);
    const n = parseNum(raw);
    onChange(n);
  };
  return (
    <div className="oc-slider">
      <Field label={label} unit={unit}>
        <input
          className="ui-input"
          inputMode="decimal"
          value={text}
          onChange={(e) => commit(e.target.value)}
        />
      </Field>
      {slider && (
        <input
          type="range"
          min={min}
          max={max}
          step={step}
          value={Math.min(max, Math.max(min, value))}
          aria-label={label}
          onChange={(e) => {
            haptic.select();
            onChange(Number(e.target.value));
          }}
        />
      )}
    </div>
  );
}

function Metric({ label, ton, usd, tone }: { label: string; ton: number; usd: number | null; tone?: "net" }) {
  return (
    <div className={`oc-metric${tone === "net" ? " net" : ""}`}>
      <span className="k">{label}</span>
      <span className="v">{formatTon(ton)} TON</span>
      {usd != null && <span className="usd">{formatUsd(usd)}</span>}
    </div>
  );
}

function BreakRows({ rows, totalLabel, total }: { rows: [string, number][]; totalLabel: string; total: number }) {
  return (
    <Panel className="oc-break">
      {rows.map(([k, v]) => (
        <div key={k} className="oc-row">
          <span className="k">{k}</span>
          <span className="v">{formatTon(v)} TON</span>
        </div>
      ))}
      <div className="oc-row total">
        <span className="k">{totalLabel}</span>
        <span className="v">{formatTon(total)} TON</span>
      </div>
    </Panel>
  );
}

export function OwnerCalcView({
  allowed,
  loading,
  facts,
  factsFailed,
}: {
  allowed: boolean;
  loading: boolean;
  facts?: GuideFacts | null;
  factsFailed?: boolean;
}) {
  const loaded = useMemo(() => economyFromGuide(facts ?? null), [facts]);
  const live = loaded?.economy ?? null;
  const missing = loaded?.missing ?? [];
  const [scenario, setScenario] = useState<CalcScenario>(DEFAULT_SCENARIO);
  const [draft, setDraft] = useState<CalcEconomy | null>(null);
  const [tonUsd, setTonUsd] = useState(0);
  const [period, setPeriod] = useState<PeriodKey>("day");
  const economy = draft ?? live;

  if (loading) return <LoadingPanel label="Проверка доступа…" />;
  if (!allowed) {
    return (
      <OwnerShell title="Нет доступа" back="/wallet">
        <ErrorPanel message="Калькулятор открыт только владельцу." />
      </OwnerShell>
    );
  }
  if (factsFailed) {
    return (
      <OwnerShell eyebrow="Кабинет владельца" title="Калькулятор экономики" back="/owner">
        <ErrorPanel message="Не удалось загрузить текущие настройки экономики" />
      </OwnerShell>
    );
  }
  if (!economy) return <LoadingPanel label="Загрузка настроек…" />;

  const days = period === "month" ? 30 : 1;
  const result = computeEconomy(scenario, economy, days);
  const usd = (ton: number) => usdOf(ton, tonUsd);
  const patchS = (p: Partial<CalcScenario>) => setScenario((s) => ({ ...s, ...p }));
  const patchE = (p: Partial<CalcEconomy>) => setDraft((s) => ({ ...(s ?? economy), ...p }));

  return (
    <OwnerShell eyebrow="Кабинет владельца" title="Калькулятор экономики" back="/owner">
      <p className="oc-note">Песочница: цифры считаются на экране и в базу не пишутся. Стартовые параметры экономики взяты из текущих настроек.</p>
      {missing.length > 0 && (
        <p className="oc-warn">
          Часть настроек не нашлась — подставлен 0, можно ввести вручную: {missing.join(", ")}.
        </p>
      )}

      <Tabs kind="blocks" label="Период расчёта" items={PERIODS} value={period} onChange={setPeriod} />

      <Panel className="oc-hero">
        <div className="oc-hero-grid">
          <Metric label="Доход проекта" ton={result.income.total} usd={usd(result.income.total)} />
          <Metric label="Выплаты игрокам" ton={result.payouts.total} usd={usd(result.payouts.total)} />
          <Metric label="Чистый итог" ton={result.net} usd={usd(result.net)} tone="net" />
          <div className="oc-metric">
            <span className="k">Доход / выплаты</span>
            <span className="v">{formatPct(result.ratioPct)}</span>
          </div>
        </div>
        <div className={`oc-status ${result.status}`}>
          <span className="lbl">{STATUS_RU[result.status]}</span>
          <span className="val">{formatPct(result.ratioPct)}</span>
        </div>
      </Panel>

      <section className="space-y-2">
        <SectionLabel>Доход по источникам</SectionLabel>
        <BreakRows
          rows={[
            ["Комиссии заданий", result.income.tasks],
            ["Реклама", result.income.ads],
            ["Комиссия Арены", result.income.arena],
            ["Попытки усиления", result.income.upgrades],
          ]}
          totalLabel="Доход проекта"
          total={result.income.total}
        />
      </section>

      <section className="space-y-2">
        <SectionLabel>Выплаты по статьям</SectionLabel>
        <BreakRows
          rows={[
            ["Майнер", result.payouts.miner],
            ["Ежедневки", result.payouts.daily],
            ["Рефералы", result.payouts.referrals],
            ["Прочие", result.payouts.other],
          ]}
          totalLabel="Выплаты игрокам"
          total={result.payouts.total}
        />
      </section>

      <section className="space-y-2">
        <SectionLabel>Сценарий</SectionLabel>
        <Panel className="oc-fields p-4">
          <NumField label="Активных игроков в день" value={scenario.activePlayers} min={0} max={5000} step={10} slider onChange={(n) => patchS({ activePlayers: n })} />
          <NumField label="Доля активных майнеров" unit="%" value={scenario.minerSharePct} min={0} max={100} step={1} slider onChange={(n) => patchS({ minerSharePct: n })} />
          <NumField label="Часов добычи в день" unit="ч" value={scenario.minerHoursPerDay} min={0} max={24} step={0.5} slider onChange={(n) => patchS({ minerHoursPerDay: n })} />
          <NumField label="Попыток усиления на игрока в месяц" value={scenario.upgradesPerPlayerMonth} min={0} max={60} step={1} slider onChange={(n) => patchS({ upgradesPerPlayerMonth: n })} />
          <NumField label="Заданий с комиссией в день" value={scenario.tasksPerDay} min={0} max={500} step={1} slider onChange={(n) => patchS({ tasksPerDay: n })} />
          <NumField label="Средний бюджет задания" unit="TON" value={scenario.avgTaskBudgetTon} min={0} max={10} step={0.01} slider onChange={(n) => patchS({ avgTaskBudgetTon: n })} />
          <NumField label="Рекламных слотов в месяц" value={scenario.adSlotsPerMonth} min={0} max={300} step={1} slider onChange={(n) => patchS({ adSlotsPerMonth: n })} />
          <NumField label="Боёв на Арене в день" value={scenario.arenaFightsPerDay} min={0} max={500} step={1} slider onChange={(n) => patchS({ arenaFightsPerDay: n })} />
          <NumField label="Средняя ставка Арены" unit="TON" value={scenario.avgArenaStakeTon} min={0} max={5} step={0.01} slider onChange={(n) => patchS({ avgArenaStakeTon: n })} />
          <NumField label="Новых рефералов до целевого уровня в месяц" value={scenario.referralsPerMonth} min={0} max={2000} step={1} slider onChange={(n) => patchS({ referralsPerMonth: n })} />
          <NumField label="Игроков с ежедневной отметкой" unit="%" value={scenario.checkinSharePct} min={0} max={100} step={1} slider onChange={(n) => patchS({ checkinSharePct: n })} />
        </Panel>
      </section>

      <section className="space-y-2">
        <SectionLabel>Параметры экономики</SectionLabel>
        <Panel className="oc-fields p-4">
          <p className="oc-note">Можно менять только здесь. Сохранённые настройки кабинета не трогаются.</p>
          <NumField label="Базовая ставка майнера" unit="TON/ч" value={economy.minerRateTonPerHour} min={0} max={0.01} step={0.00001} onChange={(n) => patchE({ minerRateTonPerHour: n })} />
          <NumField label="Средняя цена усиления" unit="TON" value={economy.upgradePriceTon} min={0} max={1} step={0.001} onChange={(n) => patchE({ upgradePriceTon: n })} />
          <NumField label="Средний шанс усиления" unit="%" value={economy.upgradeChancePct} min={0} max={100} step={1} slider onChange={(n) => patchE({ upgradeChancePct: n })} />
          <NumField label="Сумма ежедневного круга" unit="TON" value={economy.dailyCycleTon} min={0} max={1} step={0.0001} onChange={(n) => patchE({ dailyCycleTon: n })} />
          <NumField label="Реферальная награда" unit="TON" value={economy.referralRewardTon} min={0} max={5} step={0.01} onChange={(n) => patchE({ referralRewardTon: n })} />
          <NumField label="Комиссия заданий" unit="%" value={economy.taskCommissionPct} min={0} max={100} step={0.5} slider onChange={(n) => patchE({ taskCommissionPct: n })} />
          <NumField label="Комиссия Арены" unit="%" value={economy.arenaCommissionPct} min={0} max={30} step={0.5} slider onChange={(n) => patchE({ arenaCommissionPct: n })} />
          <NumField label="Средняя цена рекламного слота" unit="TON" value={economy.avgAdSlotTon} min={0} max={20} step={0.05} onChange={(n) => patchE({ avgAdSlotTon: n })} />
          <NumField label="Прочие выплаты в месяц" unit="TON" value={economy.otherPayoutsTonMonth} min={0} max={1000} step={0.1} onChange={(n) => patchE({ otherPayoutsTonMonth: n })} />
          <p className="oc-note">Шанс усиления показан для ориентира: стоимость попытки списывается и при успехе, и при неудаче, как в Сводке. Банк Арены считается как ставка × 4 места.</p>
        </Panel>
      </section>

      <section className="space-y-2">
        <SectionLabel>Курс</SectionLabel>
        <Panel className="p-4">
          <NumField label="Курс TON" unit="$" value={tonUsd} min={0} max={50} step={0.1} onChange={setTonUsd} />
          <p className="oc-note">Если курс больше нуля, рядом с итогами появляется эквивалент в долларах.</p>
        </Panel>
      </section>

      <div className="oc-actions">
        <Button
          kind="secondary"
          block
          onClick={() => {
            haptic.tap();
            setDraft(null);
          }}
        >
          Сбросить к текущим настройкам
        </Button>
      </div>
    </OwnerShell>
  );
}

export function OwnerCalc() {
  const { data: me, isLoading: meLoading } = useMe();
  const allowed = !!me?.is_owner;
  const q = useQuery({
    queryKey: ["owner-guide"],
    queryFn: () => api<GuideFacts>("/api/v1/owner-guide"),
    enabled: allowed,
    retry: false,
    staleTime: 15_000,
  });
  return (
    <OwnerCalcView
      allowed={allowed}
      loading={meLoading || (allowed && q.isLoading)}
      facts={q.data}
      factsFailed={allowed && q.isError}
    />
  );
}
