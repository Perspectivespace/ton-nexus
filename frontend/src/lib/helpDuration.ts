import { pluralIndex, tIn, type Lang } from "@/i18n";

/** Секунды из сводки помощи → длительность для {fillTimeout}. Пустая строка, если числа нет. */

function unit(lang: Lang, key: "help.fillMin" | "help.fillSec", n: number): string {
  const forms = tIn(lang, key).split("|");
  const s = forms[Math.min(pluralIndex(n, lang), forms.length - 1)] ?? "";
  return s.replaceAll("{n}", String(n));
}

export function fillTimeout(seconds: number, lang: Lang): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "";
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (minutes && !rest) return unit(lang, "help.fillMin", minutes);
  if (!minutes) return unit(lang, "help.fillSec", total);
  return `${unit(lang, "help.fillMin", minutes)} ${unit(lang, "help.fillSec", rest)}`;
}
