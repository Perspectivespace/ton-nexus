import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui";
import { t } from "@/i18n";
import { haptic } from "@/lib/haptics";
import { pushBack } from "@/lib/backButton";
import { readSeenRelease, writeSeenRelease } from "@/lib/seenRelease";

export type PlayerRelease = {
  number: number;
  date: string;
  items: string[];
};

type CurrentOut = {
  release: PlayerRelease | null;
  latest_number?: number;
};

export function WhatsNewCard({ enabled }: { enabled: boolean }) {
  const { data } = useQuery({
    queryKey: ["releases", "current"],
    queryFn: () => api<CurrentOut>("/api/v1/releases/current"),
    enabled,
    staleTime: 30_000,
  });
  const [seen, setSeen] = useState(readSeenRelease);
  const rel = data?.release ?? null;
  const latest = data?.latest_number ?? rel?.number ?? 0;
  const open = enabled && !!rel && rel.items.length > 0 && rel.number > seen;
  const okRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!enabled || !data) return;
    if (!rel && latest > seen) {
      writeSeenRelease(latest);
      setSeen(latest);
    }
  }, [enabled, data, rel, latest, seen]);

  const close = () => {
    if (!rel) return;
    writeSeenRelease(rel.number);
    setSeen(rel.number);
  };
  const closeRef = useRef(close);
  closeRef.current = close;

  useEffect(() => {
    if (!open) return;
    haptic.success();
    okRef.current?.focus();
    const back = () => closeRef.current();
    const pop = pushBack(back);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && back();
    window.addEventListener("keydown", esc);
    return () => {
      pop();
      window.removeEventListener("keydown", esc);
    };
  }, [open]);

  if (!open || !rel) return null;
  return createPortal(
    <div className="rn-scrim" role="dialog" aria-modal="true" aria-labelledby="rn-title">
      <div className="rn-card ui-cut">
        <p className="rn-kicker">{t("releases.title")}</p>
        <h2 id="rn-title" className="rn-title">
          {t("releases.heading", { n: String(rel.number), date: rel.date })}
        </h2>
        <ul className="rn-list">
          {rel.items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        <div className="rn-act">
          <Button ref={okRef} kind="primary" block onClick={close}>
            {t("releases.close")}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
