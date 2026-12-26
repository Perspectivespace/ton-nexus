import { useEffect, useRef, useState } from "react";
import { Field, Sheet } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { t, type Key } from "@/i18n";
import {
  REPORT_COMMENT_MAX,
  REPORT_REASONS,
  markReported,
  parseReportError,
  useCreateReport,
  type ReportReason,
} from "@/api/reports";

const REASON_KEY: Record<ReportReason, Key> = {
  spam: "task.reportReason.spam",
  scam: "task.reportReason.scam",
  mismatch: "task.reportReason.mismatch",
  unsafe: "task.reportReason.unsafe",
  prohibited: "task.reportReason.prohibited",
  other: "task.reportReason.other",
};

export function reportErrorText(code: string): string {
  switch (code) {
    case "duplicate":
      return t("task.reportDup");
    case "too_soon":
      return t("task.reportTooSoon");
    case "daily_limit":
      return t("task.reportDaily");
    case "own_task":
      return t("task.reportOwn");
    case "comment_required":
      return t("task.reportCommentNeed");
    case "bad_comment":
      return t("task.reportBadComment");
    case "bad_reason":
      return t("task.reportBadReason");
    default:
      return t("task.reportFailed");
  }
}

/** Шторка жалобы игрока: одна из шести причин, комментарий до 500, для «Другое» обязателен. */
export function ReportSheet({
  open,
  taskId,
  onClose,
  onSent,
}: {
  open: boolean;
  taskId: number;
  onClose: () => void;
  onSent: () => void;
}) {
  const create = useCreateReport(taskId);
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const noteRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (open) {
      setReason(null);
      setComment("");
      setError(null);
    }
  }, [open]);

  useEffect(() => {
    if (reason === "other") noteRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [reason]);

  const needComment = reason === "other" && !comment.trim();
  const ready = !!reason && !needComment && !create.isPending;

  async function send() {
    if (!reason || needComment || create.isPending) return;
    setError(null);
    try {
      await create.mutateAsync({ reason, comment: comment.trim() || null });
      markReported(taskId);
      onSent();
    } catch (e) {
      const err = parseReportError(e);
      if (err.code === "duplicate") markReported(taskId);
      setError(reportErrorText(err.code));
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t("task.reportTitle")}
      sub={t("task.reportSub")}
      footer={
        <button type="button" className="ui-btn primary w-full" disabled={!ready} onClick={() => void send()}>
          {create.isPending ? t("task.reportSending") : t("task.reportSend")}
        </button>
      }
    >
      <div className="rr-list" role="radiogroup" aria-label={t("task.reportTitle")}>
        {REPORT_REASONS.map((r) => (
          <button
            key={r}
            type="button"
            role="radio"
            aria-checked={reason === r}
            className={`rr-opt${reason === r ? " on" : ""}`}
            disabled={create.isPending}
            onClick={() => {
              haptic.select();
              setReason(r);
              setError(null);
            }}
          >
            <i className="d" aria-hidden />
            <span className="m">
              <span className="t">{t(REASON_KEY[r])}</span>
            </span>
          </button>
        ))}
      </div>
      <Field
        label={t("task.reportComment")}
        className="rr-note"
        error={needComment ? t("task.reportCommentNeed") : undefined}
        hint={needComment ? undefined : t("task.reportCommentCount", { n: comment.length, max: REPORT_COMMENT_MAX })}
      >
        <textarea
          ref={noteRef}
          className="ui-input sans"
          rows={2}
          value={comment}
          maxLength={REPORT_COMMENT_MAX}
          onChange={(e) => setComment(e.target.value)}
          placeholder={t("task.reportCommentPh")}
          disabled={create.isPending}
          aria-invalid={needComment || undefined}
        />
      </Field>
      {error && (
        <p className="rp-err" role="alert">
          {error}
        </p>
      )}
    </Sheet>
  );
}
