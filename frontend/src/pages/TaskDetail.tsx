import { AuthorBadge } from "@/components/achievements/AuthorBadge";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { useMe, useProofUpload, useTask, useTaskBuy, useTaskSubmit } from "@/api/hooks";
import {
  ScreenHeader,
  StatusPill,
  LoadingPanel,
  ErrorPanel,
  Readout,
  Field,
  useToast,
} from "@/components/ui";
import { useScreenBack } from "@/lib/backButton";
import { BackLink } from "@/components/BackLink";
import { PartnerBuyPanel } from "@/components/tasks/PartnerBuyPanel";
import { OwnerTaskPanel } from "@/components/tasks/OwnerTaskPanel";
import { DraftPublishPanel } from "@/components/tasks/DraftPublishPanel";
import { ProofUpload, proofFileError } from "@/components/tasks/ProofUpload";
import { ReportSheet } from "@/components/tasks/ReportSheet";
import { markReported, wasReported } from "@/api/reports";
import { t } from "@/i18n";
import { openExternalLink } from "@/lib/openExternalLink";

const TASK_STATUS_RU: Record<string, string> = {
  get active() { return t("taskStatus.active"); },
  get draft() { return t("taskStatus.draft"); },
  get pending_approval() { return t("taskStatus.pending"); },
  get paused() { return t("taskStatus.paused"); },
  get rejected() { return t("taskStatus.rejected"); },
  get completed() { return t("taskStatus.finished"); },
  get closed() { return t("taskStatus.closed"); },
  get cancelled() { return t("taskStatus.cancelled"); },
};

export function TaskDetail() {
  const { id } = useParams();
  const taskId = Number(id) || 0;
  const { data: me } = useMe();
  const { data: task, isLoading, error } = useTask(taskId);
  const own = me?.id === task?.creator_id;
  useScreenBack(own ? "/tasks/mine" : "/tasks");
  const submit = useTaskSubmit(taskId);
  const buy = useTaskBuy(taskId);
  const [proofText, setProofText] = useState("");
  const [proofUrl, setProofUrl] = useState("");
  const [done, setDone] = useState(false);
  const [proofFile, setProofFile] = useState<File | null>(null);
  // id уже загруженного файла: если сдача упала, повторно не грузим
  const [uploaded, setUploaded] = useState<{ file: File; id: number } | null>(null);
  const upload = useProofUpload(taskId);
  const toast = useToast();
  const [reportOpen, setReportOpen] = useState(false);
  const [reported, setReported] = useState(() => wasReported(taskId));

  async function onSubmit() {
    try {
      let proofUploadId: number | null = null;
      if (proofFile) {
        if (uploaded && uploaded.file === proofFile) {
          proofUploadId = uploaded.id;
        } else {
          const up = await upload.mutateAsync(proofFile);
          setUploaded({ file: proofFile, id: up.id });
          proofUploadId = up.id;
        }
      }
      await submit.mutateAsync({
        proof_text: proofText.trim() || null,
        proof_url: proofUrl.trim() || null,
        proof_upload_id: proofUploadId,
      });
      setDone(true);
      toast({ kind: "ok", title: t("task.submitted"), sub: t("task.submittedSub") });
    } catch (e) {
      toast({ kind: "danger", title: t("task.submitFailed"), sub: e instanceof Error ? e.message : t("ui.error") });
    }
  }

  async function onBuy() {
    if (buy.isPending) return;
    try {
      const r = await buy.mutateAsync();
      toast({
        kind: "ok",
        title: r.already ? t("task.alreadyBought") : t("task.bought"),
        sub: r.already ? t("task.notCharged") : `−${Number(r.amount)} TON${r.xp ? ` · +${r.xp} XP` : ""}`,
      });
    } catch (e) {
      toast({ kind: "danger", title: t("task.buyFailed"), sub: e instanceof Error ? e.message : t("ui.error") });
    }
  }

  if (isLoading) return <LoadingPanel label={t("task.loading")} />;
  if (error || !task) return <ErrorPanel message={t("task.notFound")} />;

  const slotsLeft = task.total_slots - task.filled_slots;
  const levelOk = (me?.level ?? 1) >= task.min_level;
  const isOwn = me?.id === task.creator_id;
  const isPartnerTask = task.task_type === "partner";
  const minePending = task.my_status === "pending" || done || submit.isSuccess;
  const mineDone = task.my_status === "approved";
  const mineLocked = minePending || mineDone;
  const canSubmit =
    task.status === "active" && slotsLeft > 0 && levelOk && !isOwn && !mineLocked;
  const proofRequired = !!task.proof_required;
  const proofAllowed = proofRequired || task.task_type === "visit" || task.task_type === "campaign";
  const proofErr = proofFileError(proofFile);
  const unpublished = task.status === "draft" || task.status === "pending_approval" || task.status === "rejected";
  const sending = submit.isPending || upload.isPending;
  const submitBlocked =
    sending ||
    !!proofErr ||
    (proofRequired ? !proofFile : !proofText.trim() && !proofUrl.trim() && !proofFile);

  return (
    <div className="space-y-5 min-w-0 max-w-full">
      <ScreenHeader
        eyebrow={t("task.title")}
        title={task.title}
        action={<BackLink to={own ? "/tasks/mine" : "/tasks"} label={own ? t("myTasks.title") : t("task.feed")} />}
      />

      <div className="ui-cut hero space-y-4 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill tone={task.status === "active" ? "live" : "neutral"}>{TASK_STATUS_RU[task.status] ?? task.status}</StatusPill>
          <StatusPill tone={slotsLeft > 0 ? "ok" : "warn"}>
            {isPartnerTask ? t("task.sold") : t("task.taken")} {task.filled_slots}{" "}{t("task.of")}{" "}{task.total_slots}
          </StatusPill>
          {!levelOk && <StatusPill tone="danger">{t("task.needLvl")}{" "}{task.min_level}</StatusPill>}
          {proofRequired && <StatusPill tone="neutral">{t("task.needScreenshot")}</StatusPill>}
          {isOwn && <StatusPill tone="neutral">{t("task.yours")}</StatusPill>}
          {minePending && !isPartnerTask && <StatusPill tone="warn">{t("task.minePending")}</StatusPill>}
          {mineDone && !isPartnerTask && <StatusPill tone="ok">{t("task.mineDone")}</StatusPill>}
          {task.creator_badge && <AuthorBadge badge={task.creator_badge} />}
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Readout
            label={isPartnerTask ? t("task.price") : t("task.reward")}
            value={isPartnerTask ? String(Number(task.reward)) : Number(task.reward).toFixed(4)}
            unit="TON"
            hint={isPartnerTask && task.partner_name ? t("task.partner", { partnerName: task.partner_name }) : undefined}
          />
          <Readout label={t("task.xp")} value={`+${task.xp_reward}`} unit="XP" />
        </div>

        <div>
          <p className="eyebrow mb-2">{t("task.brief")}</p>
          <p className="text-[14px] leading-relaxed whitespace-pre-wrap">{task.description}</p>
        </div>

        {task.target_url && (
          <button
            type="button"
            className="ui-btn secondary sm"
            onClick={() => openExternalLink(task.target_url!)}
          >
            {t("task.openLink")}
          </button>
        )}
      </div>

      {isPartnerTask && (
        <PartnerBuyPanel
          state={{
            status: task.status,
            price: task.reward,
            slotsLeft,
            minLevel: task.min_level,
            myLevel: me?.level ?? 1,
            myBalance: me?.balance ?? null,
            isPartner: me?.id != null && me.id === task.partner_user_id,
            purchased: !!task.purchased || !!buy.data,
            pending: buy.isPending,
            error: buy.isError ? (buy.error instanceof Error ? buy.error.message : t("task.buyError")) : null,
          }}
          onBuy={onBuy}
        />
      )}

      <DraftPublishPanel task={task} me={me} />

      {me?.is_owner && <OwnerTaskPanel taskId={task.id} />}

      {me && !isOwn && (
        <div className="ui-cut p-4">
          {reported ? (
            <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">{t("task.reportSent")}</p>
          ) : (
            <button type="button" className="ui-btn secondary block" onClick={() => setReportOpen(true)}>
              {t("task.report")}
            </button>
          )}
        </div>
      )}

      <ReportSheet
        open={reportOpen}
        taskId={task.id}
        onClose={() => {
          setReportOpen(false);
          if (wasReported(task.id)) setReported(true);
        }}
        onSent={() => {
          markReported(task.id);
          setReported(true);
          setReportOpen(false);
          toast({ kind: "ok", title: t("task.reportOk"), sub: t("task.reportOkSub") });
        }}
      />

      {!isPartnerTask && unpublished && (
        <div className="ui-cut space-y-2 p-5">
          <p className="eyebrow">{t("task.submission")}</p>
          <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">
            {task.status === "draft"
              ? t("task.unpublished")
              : task.status === "pending_approval"
                ? t("task.pendingHint")
                : t("task.rejectedHint")}
          </p>
        </div>
      )}

      {!isPartnerTask && !unpublished && (
        <div className="ui-cut space-y-4 p-5">
          <div className="flex items-center justify-between">
            <p className="eyebrow">{t("task.submission")}</p>
            <StatusPill
              tone={mineDone ? "ok" : minePending ? "warn" : canSubmit ? "live" : "neutral"}
            >
              {mineDone
                ? t("task.mineDone")
                : minePending
                  ? t("task.minePending")
                  : canSubmit
                    ? t("task.ready")
                    : t("taskStatus.closed")}
            </StatusPill>
          </div>

          {!canSubmit && !mineLocked && (
            <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">
              {isOwn
                ? t("task.ownTask")
                : !levelOk
                  ? t("task.levelRequired", { minLevel: task.min_level })
                  : slotsLeft <= 0
                    ? t("task.noSlots")
                    : task.status !== "active"
                      ? t("task.inactive")
                      : t("task.cantSubmit")}
            </p>
          )}

          {mineLocked && (
            <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">
              {mineDone ? t("task.mineDoneHint") : t("task.minePendingHint")}
            </p>
          )}

          {!mineLocked && task.my_status === "rejected" && canSubmit && (
            <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">{t("task.mineRejectedHint")}</p>
          )}

          {(canSubmit || (minePending && (done || submit.isSuccess))) && (
            <>
              {proofAllowed && !mineLocked && (
                <ProofUpload
                  file={proofFile}
                  onChange={(f) => setProofFile(f)}
                  required={proofRequired}
                  disabled={sending}
                />
              )}
              <Field label={proofRequired ? t("task.commentOptional") : t("task.proofText")}>
                <textarea
                  className="ui-input"
                  value={proofText}
                  disabled={mineLocked || sending}
                  onChange={(e) => setProofText(e.target.value)}
                  placeholder={proofRequired ? t("task.commentPh") : t("task.proofPh")}
                />
              </Field>
              {!proofRequired && (
                <Field label={t("task.proofLink")}>
                  <input
                    className="ui-input"
                    value={proofUrl}
                    disabled={mineLocked || sending}
                    onChange={(e) => setProofUrl(e.target.value)}
                    placeholder="https://…"
                  />
                </Field>
              )}

              {canSubmit && (
                <button
                  type="button"
                  className="ui-btn primary block"
                  disabled={submitBlocked}
                  onClick={onSubmit}
                >
                  {upload.isPending ? t("proof.loading") : submit.isPending ? t("task.sending") : t("task.submit")}
                </button>
              )}
            </>
          )}

          {(submit.isError || upload.isError) && (
            <ErrorPanel
              message={
                upload.isError
                  ? upload.error instanceof Error
                    ? upload.error.message
                    : t("task.screenshotFailed")
                  : submit.error instanceof Error
                    ? submit.error.message
                    : t("task.submitError")
              }
            />
          )}

          <AnimatePresence>
            {(minePending && (done || submit.isSuccess)) && (
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-xl border border-[var(--success)]/25 bg-[var(--success)]/5 p-4 text-[13px] leading-relaxed"
              >
                {t("task.sentToMod")}{" "}
                <span className="mono font-semibold text-[var(--success)]">
                  {Number(task.reward).toFixed(4)} TON
                </span>
                {task.xp_reward > 0 && t("task.plusXp", { xpReward: task.xp_reward })}.
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
