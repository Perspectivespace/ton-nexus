import { useState } from "react";
import { Panel } from "@/components/ui";
import { t } from "@/i18n";
import { haptic } from "@/lib/haptics";
import { festiveClock, festiveGreetOpen, festiveSeasonYear, writeFestiveGreetYear } from "@/lib/festive";

function PineMark() {
  return (
    <svg className="fest-greet-ico" viewBox="0 0 28 28" width="22" height="22" aria-hidden>
      <defs>
        <linearGradient id="festPine" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#6AA888" />
          <stop offset="1" stopColor="#2C5A44" />
        </linearGradient>
        <linearGradient id="festBauble" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#E2C48A" />
          <stop offset=".5" stopColor="#B08948" />
          <stop offset="1" stopColor="#6E5428" />
        </linearGradient>
      </defs>
      <path d="M14 3.2 18.6 10H9.4Z" fill="url(#festPine)" />
      <path d="M14 7.4 20.4 16H7.6Z" fill="url(#festPine)" />
      <path d="M14 12.2 22 23.2H6Z" fill="url(#festPine)" />
      <rect x="12.6" y="22.6" width="2.8" height="3.2" rx=".4" fill="#6E5428" />
      <circle cx="20.4" cy="18.6" r="3.1" fill="url(#festBauble)" />
      <ellipse cx="19.4" cy="17.6" rx=".8" ry="1.1" fill="#fff" opacity=".45" />
      <rect x="19.7" y="15.1" width="1.4" height="1.1" rx=".2" fill="#C9C2B4" />
    </svg>
  );
}

/** Плашка на главной. После закрытия не показывается до следующего сезона. */
export function FestiveGreet() {
  const now = festiveClock();
  const [open, setOpen] = useState(() => festiveGreetOpen(now));
  if (!open) return null;
  return (
    <Panel wrapClassName="fest-greet-wrap" className="fest-greet" cut="s">
      <PineMark />
      <div className="fest-greet-copy">
        <p className="fest-greet-title">{t("home.festiveTitle")}</p>
        <p className="fest-greet-wish">{t("home.festiveWish")}</p>
      </div>
      <button
        type="button"
        className="fest-greet-x"
        aria-label={t("home.festiveClose")}
        onClick={() => {
          haptic.tap();
          writeFestiveGreetYear(festiveSeasonYear(festiveClock()));
          setOpen(false);
        }}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden>
          <path d="M3.2 3.2 12.8 12.8M12.8 3.2 3.2 12.8" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
      </button>
    </Panel>
  );
}
