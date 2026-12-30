import type { OwnerSignal } from "@/api/ownerUsers";

/** Список сигналов сводки: warn заметно, info спокойно. Числа уже есть в тексте — сырые ключи не показываем. */
export function SignalList({ signals }: { signals: OwnerSignal[] }) {
  const rows = signals.filter((s) => !(s.code === "integrity" && s.severity !== "warn"));
  if (!rows.length) {
    return <p className="ou-note">Сигналов нет.</p>;
  }
  return (
    <ul className="ou-signals">
      {rows.map((s) => (
        <li key={s.code} className={`ou-signal ${s.severity === "warn" ? "warn" : "info"}`}>
          <p className="ou-signal-text">{s.text}</p>
        </li>
      ))}
    </ul>
  );
}
