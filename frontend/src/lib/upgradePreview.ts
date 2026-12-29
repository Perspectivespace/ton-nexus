import type { MinerStatEffect, MinerStatKey, MinerStatPreview } from "@/api/types";

const pctFmt = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(Math.round(n * 100) / 100)}%`;

export function bpToPctLabel(bp: number): string {
  const n = bp / 100;
  const rounded = Math.round(n * 10) / 10;
  return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1)}%`;
}

export function formatTonAmount(raw: string | undefined): string {
  if (raw == null || raw === "") return "—";
  const n = Number(raw);
  if (!Number.isFinite(n)) return raw;
  const fixed = n.toFixed(8).replace(/\.?0+$/, "");
  return fixed === "-0" ? "0" : fixed;
}

export function formatHours(h: number | undefined): string {
  if (h == null || !Number.isFinite(h)) return "—";
  const rounded = Math.round(h * 100) / 100;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/0$/, "");
}

export function luckSpreadLabel(effect: MinerStatEffect, noneLabel: string): string {
  const lo = effect.min_bp ?? 0;
  const hi = effect.max_bp ?? 0;
  if (lo === 0 && hi === 0) return noneLabel;
  return `${pctFmt(lo / 100)}…${pctFmt(hi / 100)}`;
}

export function capacityBonusPct(effect: MinerStatEffect): number {
  const mult = Number(effect.multiplier ?? "1");
  if (!Number.isFinite(mult)) return 0;
  return (mult - 1) * 100;
}

export function effectNowLabel(
  key: MinerStatKey,
  effect: MinerStatEffect,
  labels: {
    tonPerHour: string;
    tonPerCycle: string;
    hours: string;
    noSpread: string;
    relief: string;
  },
): string {
  if (key === "power") return `${formatTonAmount(effect.ton_per_hour)} ${labels.tonPerHour}`;
  if (key === "capacity") {
    return `${pctFmt(capacityBonusPct(effect))} · ${formatTonAmount(effect.ton_per_cycle)} ${labels.tonPerCycle}`;
  }
  if (key === "acceleration") return `${formatHours(effect.cycle_hours)} ${labels.hours}`;
  if (key === "luck") return luckSpreadLabel(effect, labels.noSpread);
  const relief = (effect.relief_bp ?? 0) / 100;
  return `${labels.relief} ${pctFmt(relief)}`;
}

export function schemaValue(stat: MinerStatPreview, labels: { tonPerHour: string; tonPerCycle: string; hours: string; noSpread: string; success: string }): string {
  if (stat.key === "power") return `${formatTonAmount(stat.effect.ton_per_hour)} ${labels.tonPerHour}`;
  if (stat.key === "capacity") return `${formatTonAmount(stat.effect.ton_per_cycle)} ${labels.tonPerCycle}`;
  if (stat.key === "acceleration") return `${formatHours(stat.effect.cycle_hours)} ${labels.hours}`;
  if (stat.key === "luck") return luckSpreadLabel(stat.effect, labels.noSpread);
  const relief = (stat.effect.relief_bp ?? 0) / 100;
  const sign = relief > 0 ? "+" : relief < 0 ? "−" : "";
  return `${sign}${Math.abs(Math.round(relief * 100) / 100)}% ${labels.success}`;
}

export function levelFill(level: number, cap: number): number {
  if (cap <= 0) return 0;
  return Math.max(0, Math.min(1, level / cap));
}

/** Эффект «было → стало» после успешного усиления. Берём снимок preview до попытки. */
export function effectBeforeAfter(
  key: MinerStatKey,
  before: MinerStatEffect,
  after: MinerStatEffect,
  labels: {
    tonPerHour: string;
    tonPerCycle: string;
    hours: string;
    noSpread: string;
    relief: string;
    perCycle: string;
  },
): string {
  if (key === "power") {
    return `${formatTonAmount(before.ton_per_hour)} → ${formatTonAmount(after.ton_per_hour)} ${labels.tonPerHour}`;
  }
  if (key === "capacity") {
    return `${pctFmt(capacityBonusPct(before))} → ${pctFmt(capacityBonusPct(after))} ${labels.perCycle}, ${formatTonAmount(before.ton_per_cycle)} → ${formatTonAmount(after.ton_per_cycle)} ${labels.tonPerCycle}`;
  }
  if (key === "acceleration") {
    return `${formatHours(before.cycle_hours)} → ${formatHours(after.cycle_hours)} ${labels.hours}`;
  }
  if (key === "luck") {
    return `${luckSpreadLabel(before, labels.noSpread)} → ${luckSpreadLabel(after, labels.noSpread)}`;
  }
  const a = (before.relief_bp ?? 0) / 100;
  const b = (after.relief_bp ?? 0) / 100;
  return `${labels.relief} ${pctFmt(a)} → ${pctFmt(b)}`;
}
