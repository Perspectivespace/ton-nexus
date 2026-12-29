import { useRef, useState } from "react";
import { usePublishTask, type TaskDetail } from "@/api/hooks";
import type { MeOut } from "@/api/types";
import { Button, Sheet, useToast } from "@/components/ui";
import { t } from "@/i18n";

function tonLabel(v: string | null | undefined): string | null {
  if (v == null || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? String(n) : null;
}

/** Черновик на экране задания: автор публикует и платит; чужой черновик владельцу/админу — только плашка. */
export function DraftPublishPanel({ task, me }: { task: TaskDetail; me: MeOut | undefined }) {
  const publish = usePublishTask();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);

  if (!me || task.status !== "draft") return null;

  const isAuthor = me.id === task.creator_id;
  const staff = !!(me.is_owner || me.is_admin);
  const cost = tonLabel(task.publish_cost ?? null);

  if (!isAuthor && staff) {
    return (
      <div className="ui-cut p-4 min-w-0" data-testid="draft-wait-pay">
        <p className="text-[13px] leading-relaxed text-[var(--text)]">
          Черновик: задание одобрено, ждёт оплаты бюджета автором ({cost ?? "…"} TON). После оплаты станет активным.
        </p>
      </div>
    );
  }

  if (!isAuthor) return null;

  const pending = busy || publish.isPending;
  const charge = cost != null && Number(cost) > 0;

  async function onPublish() {
    if (pending || lock.current) return;
    lock.current = true;
    setBusy(true);
    try {
      await publish.mutateAsync(task.id);
      setConfirm(false);
      toast({ kind: "ok", title: t("task.published"), sub: charge ? t("task.publishedCharged", { cost: cost ?? "" }) : undefined });
    } catch (e) {
      toast({
        kind: "danger",
        title: t("task.publishFailed"),
        sub: e instanceof Error ? e.message : t("ui.error"),
      });
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return (
    <div className="ui-cut space-y-3 p-4 min-w-0" data-testid="draft-publish">
      <p className="text-[13px] leading-relaxed text-[var(--text-2)]">{t("task.draftHint")}</p>
      <Button
        kind="primary"
        block
        disabled={pending || cost == null}
        onClick={() => setConfirm(true)}
      >
        {pending
          ? t("task.publishing")
          : charge
            ? t("task.publishCharge", { cost: cost ?? "" })
            : t("task.publishFree")}
      </Button>
      <Sheet
        open={confirm}
        onClose={() => {
          if (!pending) setConfirm(false);
        }}
        title={t("task.publishConfirmTitle")}
        footer={
          <div className="flex flex-col gap-2">
            <Button kind="primary" block disabled={pending} onClick={() => void onPublish()}>
              {pending ? t("task.publishing") : t("task.publishConfirm")}
            </Button>
            <Button kind="secondary" block disabled={pending} onClick={() => setConfirm(false)}>
              {t("task.publishCancel")}
            </Button>
          </div>
        }
      >
        <p className="text-[14px] leading-relaxed" data-testid="publish-confirm">
          {charge ? t("task.publishConfirmBody", { cost: cost ?? "" }) : t("task.publishConfirmFree")}
        </p>
      </Sheet>
    </div>
  );
}
