import type { OwnerSignal } from "@/api/ownerUsers";

function nums(n: Record<string, string | number>): string {
  return Object.entries(n)
    .map(([k, v]) => `${k}: ${v}`)
    .join(" · ");
}

/** Список сигналов сводки: warn заметно, info спокойно. */
export function SignalList({ signals }: { signals: OwnerSignal[] }) {
  if (!signals.length) {
    return <p className="ou-note">Сигналов нет.</p>;
  }
  return (
    <ul className="ou-signals">
      {signals.map((s) => (
        <li key={s.code} className={`ou-signal ${s.severity === "warn" ? "warn" : "info"}`}>
          <p className="ou-signal-text">{s.text}</p>
          {s.numbers && Object.keys(s.numbers).length > 0 ? (
            <p className="ou-signal-nums ui-num">{nums(s.numbers)}</p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
