import { useState } from "react";
import { BrandMark, BrandWordmark } from "@/components/Brand";
import { Button, Panel } from "@/components/ui";
import { t } from "@/i18n";

/** Полноэкранная заглушка для игроков, админов и амбассадоров, пока город на паузе. */
export function CityPauseStub({
  reason,
  onCheck,
}: {
  reason?: string;
  onCheck: () => Promise<unknown> | unknown;
}) {
  const [busy, setBusy] = useState(false);
  const check = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await onCheck();
    } finally {
      setBusy(false);
    }
  };
  const note = (reason ?? "").trim();
  return (
    <div className="cp-stub" role="alertdialog" aria-labelledby="cp-stub-title" aria-modal="true">
      <Panel className="cp-stub-card ui-cut">
        <div className="mb-3 flex items-center justify-center gap-2">
          <BrandMark size={28} />
          <BrandWordmark height={12} />
        </div>
        <p className="cp-stub-kicker">Neon Nexus</p>
        <h1 id="cp-stub-title" className="cp-stub-title">
          {t("pause.title")}
        </h1>
        <p className="cp-stub-lead">{t("pause.lead")}</p>
        {note ? (
          <div className="cp-stub-reason">
            <span className="k">{t("pause.reason")}</span>
            <p className="v">{note}</p>
          </div>
        ) : null}
        <div className="cp-stub-scan" aria-hidden />
        <Button kind="primary" block disabled={busy} onClick={() => void check()}>
          {busy ? t("pause.checking") : t("pause.check")}
        </Button>
      </Panel>
    </div>
  );
}
