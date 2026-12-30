import { haptic } from "@/lib/haptics";
import { formatTonAmount } from "@/lib/upgradePreview";

export type BreakdownGroup = {
  group: string;
  label: string;
  amount: string;
  count: number;
};

const TONE: Record<string, string> = {
  tasks: "g-tasks",
  referrals: "g-referrals",
  miner: "g-miner",
  wheel: "g-wheel",
  daily: "g-daily",
  promo: "g-promo",
  achievements: "g-achievements",
  arena: "g-arena",
  refunds: "g-refunds",
  admin: "g-admin",
  deposits: "g-deposits",
  tower: "g-tower",
  other: "g-other",
};

function num(v: string): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

/** Составная полоса дохода и список групп. Тап по группе можно повесить снаружи.
 *  `compact` — только полоса, без списка (свёрнутый блок в Кассе). */
export function IncomeBreakdown({
  groups,
  active,
  onSelect,
  compact = false,
}: {
  groups: BreakdownGroup[];
  active?: string | null;
  onSelect?: (group: string | null) => void;
  compact?: boolean;
}) {
  const total = groups.reduce((s, g) => s + num(g.amount), 0);
  return (
    <div className="ou-break">
      <div className="ou-bar" role="img" aria-label="Разбивка дохода по источникам">
        {groups.map((g) => {
          const pct = total > 0 ? (num(g.amount) / total) * 100 : 0;
          if (pct <= 0) return null;
          return (
            <span
              key={g.group}
              className={`ou-bar-seg ${TONE[g.group] ?? "g-other"}`}
              style={{ width: `${pct}%` }}
              title={`${g.label} ${pct.toFixed(0)}%`}
            />
          );
        })}
      </div>
      {compact ? null : (
      <ul className="ou-break-list">
        {groups.map((g) => {
          const pct = total > 0 ? Math.round((num(g.amount) / total) * 100) : 0;
          const selected = active === g.group;
          const body = (
            <>
              <span className={`ou-swatch ${TONE[g.group] ?? "g-other"}`} aria-hidden />
              <span className="ou-break-name">{g.label}</span>
              <span className="ou-break-meta">
                <span className="ui-num">{formatTonAmount(g.amount)}</span> TON · {pct}% · {g.count}
              </span>
            </>
          );
          return (
            <li key={g.group}>
              {onSelect ? (
                <button
                  type="button"
                  className={`ou-break-row${selected ? " on" : ""}`}
                  aria-pressed={selected}
                  onClick={() => {
                    haptic.tap();
                    onSelect(selected ? null : g.group);
                  }}
                >
                  {body}
                </button>
              ) : (
                <div className="ou-break-row">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
      )}
    </div>
  );
}
