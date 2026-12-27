import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { CityPauseOut } from "@/api/types";
import { Button, Field, Panel, SectionLabel, StatusPill } from "@/components/ui";
import { haptic } from "@/lib/haptics";

const REASON_MAX = 180;

async function fetchPause() {
  return api<CityPauseOut>("/api/v1/city-pause");
}

/** Переключатель «Город открыт / На паузе» для кабинета владельца и экрана деплоера. */
export function CityPauseToggle() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["city-pause"], queryFn: fetchPause });
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (q.data) setReason(q.data.reason ?? "");
  }, [q.data]);

  useEffect(() => {
    if (location.hash === "#city-pause") {
      document.getElementById("city-pause")?.scrollIntoView({ block: "start" });
    }
  }, [q.data]);

  const save = useMutation({
    mutationFn: (body: { paused: boolean; reason: string }) =>
      api<CityPauseOut>("/api/v1/city-pause", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (data) => {
      qc.setQueryData(["city-pause"], data);
      void qc.invalidateQueries({ queryKey: ["me"] });
      setMsg(data.paused ? "Город на паузе" : "Город открыт");
    },
    onError: (e) => setMsg(e instanceof Error ? e.message : "Не удалось сохранить"),
  });

  const paused = !!q.data?.paused;
  const apply = (next: boolean) => {
    setMsg(null);
    haptic.tap();
    save.mutate({ paused: next, reason: reason.trim() });
  };

  return (
    <Panel className="cp-toggle space-y-3 p-4" id="city-pause">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Пауза города</SectionLabel>
        <StatusPill tone={paused ? "warn" : "ok"}>{paused ? "на паузе" : "открыт"}</StatusPill>
      </div>
      <p className="ui-sec">
        Пока город на паузе, игроки, админы и амбассадоры видят заглушку. Владелец и деплоер работают как обычно.
      </p>
      <div className="cp-toggle-row" role="group" aria-label="Состояние города">
        <Button kind={paused ? "secondary" : "primary"} disabled={save.isPending || q.isLoading} onClick={() => apply(false)}>
          Город открыт
        </Button>
        <Button kind={paused ? "primary" : "secondary"} disabled={save.isPending || q.isLoading} onClick={() => apply(true)}>
          На паузе
        </Button>
      </div>
      <Field label="Причина" hint={`Необязательно, до ${REASON_MAX} символов. Игроки увидят её на заглушке.`}>
        <input
          className="ui-input"
          value={reason}
          maxLength={REASON_MAX}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Например: обновление выплат"
        />
      </Field>
      <div className="cp-toggle-actions">
        <Button
          kind="secondary"
          disabled={save.isPending || q.isLoading}
          onClick={() => apply(paused)}
        >
          Сохранить причину
        </Button>
      </div>
      {q.error && <p className="ui-sec">Не удалось загрузить статус паузы.</p>}
      {msg && <p className="ui-sec">{msg}</p>}
    </Panel>
  );
}
