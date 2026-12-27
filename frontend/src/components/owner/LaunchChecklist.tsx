import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { LaunchChecklistOut } from "@/api/types";
import { Button, Panel, SectionLabel, StatusPill } from "@/components/ui";
import { haptic } from "@/lib/haptics";

async function fetchChecklist() {
  return api<LaunchChecklistOut>("/api/v1/admin/launch-checklist");
}

function formatResetAt(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("ru-RU", { timeZone: "Europe/Moscow" });
}

/** Полный блок чеклиста в кабинете владельца. Скрыт, пока чеклист не активен. */
export function LaunchChecklist() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["launch-checklist"], queryFn: fetchChecklist });
  const save = useMutation({
    mutationFn: (manual: Record<string, boolean>) =>
      api<LaunchChecklistOut>("/api/v1/admin/launch-checklist", {
        method: "PUT",
        body: JSON.stringify({ manual }),
      }),
    onSuccess: (data) => {
      qc.setQueryData(["launch-checklist"], data);
    },
  });
  const close = useMutation({
    mutationFn: () => api<LaunchChecklistOut>("/api/v1/admin/launch-checklist/close", { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(["launch-checklist"], data);
    },
  });

  if (q.isLoading || !q.data?.active) return null;
  const data = q.data;

  const toggle = (id: string, done: boolean) => {
    if (!data.can_edit) return;
    haptic.tap();
    const manual = Object.fromEntries(data.manual.map((row) => [row.id, row.id === id ? done : row.done]));
    save.mutate(manual);
  };

  return (
    <Panel className="lc-panel space-y-3 p-4" id="launch-checklist">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Чеклист перед запуском</SectionLabel>
        <StatusPill tone="warn">после сброса</StatusPill>
      </div>
      {data.reset_at && <p className="ui-sec">Сброс: {formatResetAt(data.reset_at)} МСК</p>}
      <p className="ui-label">Автопроверки</p>
      {data.auto.map((row) => (
        <div className="lc-row" key={row.id}>
          <span className="lc-mark" aria-hidden="true">
            {row.ok ? "✓" : "!"}
          </span>
          <div>
            <p>{row.label}</p>
            <p className="ui-sec">{row.detail}</p>
          </div>
        </div>
      ))}
      <p className="ui-label">Ручные пункты</p>
      {data.manual.map((row) => (
        <label className="lc-manual" key={row.id}>
          <input
            type="checkbox"
            checked={row.done}
            disabled={!data.can_edit || save.isPending}
            onChange={(e) => toggle(row.id, e.target.checked)}
          />
          <span>{row.label}</span>
        </label>
      ))}
      {data.can_edit && (
        <Button
          kind="secondary"
          block
          disabled={close.isPending}
          onClick={() => {
            haptic.tap();
            close.mutate();
          }}
        >
          Завершить и скрыть чеклист
        </Button>
      )}
      {(q.error || save.error || close.error) && (
        <p className="ui-sec">Не удалось обновить чеклист.</p>
      )}
    </Panel>
  );
}

/** Компактный статус на экране деплоера. */
export function LaunchChecklistCompact({ canOpenOwner }: { canOpenOwner: boolean }) {
  const q = useQuery({ queryKey: ["launch-checklist"], queryFn: fetchChecklist });
  if (!q.data?.active) return null;
  return (
    <Panel className="lc-compact space-y-2 p-4">
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Чеклист перед запуском</SectionLabel>
        <StatusPill tone="warn">активен</StatusPill>
      </div>
      <p className="ui-sec">После сброса владелец проверяет настройки и снимает город с паузы.</p>
      {canOpenOwner ? (
        <Link to="/owner#launch-checklist">Открыть чеклист в кабинете</Link>
      ) : (
        <p className="ui-sec">Чеклист отмечает владелец в кабинете.</p>
      )}
    </Panel>
  );
}
