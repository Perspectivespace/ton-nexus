import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { CityResetPreview, CityResetResult } from "@/api/types";
import { Button, Field, Panel, SectionLabel, StatusPill } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { CITY_RESET_DELAY_MS, cityResetPhraseOk } from "@/lib/cityReset";

const SUMMARY_LABELS: { key: keyof CityResetPreview["summary"]; label: string }[] = [
  { key: "users", label: "Пользователи" },
  { key: "nonzero_balances", label: "Ненулевые балансы" },
  { key: "tasks", label: "Задания" },
  { key: "games", label: "Игры" },
  { key: "wheel_ops", label: "Операции колеса" },
  { key: "deposits", label: "Пополнения" },
  { key: "withdraws", label: "Выводы" },
  { key: "promos", label: "Промокоды" },
  { key: "ads", label: "Объявления" },
  { key: "tickets", label: "Тикеты (сохранятся)" },
  { key: "wallets", label: "Кошельки (сохранятся)" },
  { key: "client_errors", label: "Ошибки клиента" },
];

async function fetchPreview() {
  return api<CityResetPreview>("/api/v1/admin/city-reset/preview");
}

/** Полный сброс города: только экран деплоера, три шага подтверждения. */
export function CityResetPanel() {
  const qc = useQueryClient();
  const preview = useQuery({ queryKey: ["city-reset-preview"], queryFn: fetchPreview });
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [phrase, setPhrase] = useState("");
  const [understood, setUnderstood] = useState(false);
  const [armed, setArmed] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const expected = preview.data?.phrase ?? "";
  const phraseOk = cityResetPhraseOk(phrase, expected || undefined);
  const step2Ready = phraseOk && understood;

  useEffect(() => {
    if (step !== 3) {
      setArmed(false);
      return;
    }
    setArmed(false);
    const t = window.setTimeout(() => setArmed(true), CITY_RESET_DELAY_MS);
    return () => window.clearTimeout(t);
  }, [step]);

  const run = useMutation({
    mutationFn: () =>
      api<CityResetResult>("/api/v1/admin/city-reset", {
        method: "POST",
        body: JSON.stringify({ phrase: phrase.trim(), confirmed: understood }),
      }),
    onSuccess: (data) => {
      haptic.collect();
      setMsg("Город сброшен и поставлен на паузу. Откройте чеклист в кабинете владельца.");
      setStep(1);
      setPhrase("");
      setUnderstood(false);
      void qc.invalidateQueries({ queryKey: ["city-reset-preview"] });
      void qc.invalidateQueries({ queryKey: ["city-pause"] });
      void qc.invalidateQueries({ queryKey: ["launch-checklist"] });
      void qc.invalidateQueries({ queryKey: ["me"] });
      if (data.reason) setMsg(`Город сброшен. Пауза: ${data.reason}`);
    },
    onError: (e) => setMsg(e instanceof Error ? e.message : "Не удалось выполнить сброс"),
  });

  return (
    <Panel className="cr-panel space-y-3 p-4" id="city-reset">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Полный сброс города</SectionLabel>
        <StatusPill tone="danger">необратимо</StatusPill>
      </div>
      <p className="ui-sec">
        Только деплоер. Три шага: сводка, контрольная фраза и финальная кнопка с паузой 3 секунды.
      </p>
      <ol className="cr-steps" aria-label="Шаги подтверждения">
        <li aria-current={step === 1 ? "step" : undefined}>1. Сводка</li>
        <li aria-current={step === 2 ? "step" : undefined}>2. Фраза</li>
        <li aria-current={step === 3 ? "step" : undefined}>3. Сброс</li>
      </ol>

      {preview.isLoading && <p className="ui-sec">Загружаем сводку из базы…</p>}
      {preview.error && <p className="ui-sec">Не удалось загрузить сводку сброса.</p>}

      {preview.data && step === 1 && (
        <>
          <p className="ui-label">Что обнулится</p>
          <ul className="cr-list">
            {preview.data.wipe.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="ui-label">Что сохранится</p>
          <ul className="cr-list">
            {preview.data.keep.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="ui-label">Сейчас в базе</p>
          <dl className="cr-summary">
            {SUMMARY_LABELS.map(({ key, label }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{preview.data.summary[key]}</dd>
              </div>
            ))}
          </dl>
          <div className="cr-actions">
            <Button
              kind="secondary"
              onClick={() => {
                setMsg(null);
                setStep(2);
              }}
            >
              Дальше
            </Button>
          </div>
        </>
      )}

      {preview.data && step === 2 && (
        <>
          <Field label="Контрольная фраза" hint={`Введите точно: ${preview.data.phrase}`}>
            <input
              className="ui-input"
              value={phrase}
              onChange={(e) => setPhrase(e.target.value)}
              autoComplete="off"
              spellCheck={false}
              aria-label="Контрольная фраза"
            />
          </Field>
          <label className="cr-check">
            <input
              type="checkbox"
              checked={understood}
              onChange={(e) => setUnderstood(e.target.checked)}
            />
            <span>Понимаю, что отменить это действие нельзя</span>
          </label>
          <div className="cr-actions">
            <Button kind="secondary" onClick={() => setStep(1)}>
              Назад
            </Button>
            <Button kind="secondary" disabled={!step2Ready} onClick={() => setStep(3)}>
              Дальше
            </Button>
          </div>
        </>
      )}

      {preview.data && step === 3 && (
        <>
          <p className="ui-sec">
            После сброса город встанет на паузу. Игроки не зайдут, пока владелец не проверит настройки.
          </p>
          {!armed && <p className="ui-sec">Кнопка станет доступна через 3 секунды.</p>}
          <div className="cr-actions">
            <Button kind="secondary" onClick={() => setStep(2)} disabled={run.isPending}>
              Назад
            </Button>
            <Button
              kind="danger"
              disabled={!armed || !step2Ready || run.isPending}
              onClick={() => {
                setMsg(null);
                run.mutate();
              }}
            >
              Выполнить полный сброс
            </Button>
          </div>
        </>
      )}
      {msg && <p className="ui-sec">{msg}</p>}
    </Panel>
  );
}
