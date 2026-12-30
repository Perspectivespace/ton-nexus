import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import {
  useMe,
  usePendingSubmissions,
  useReviewSubmission,
  usePendingTaskApprovals,
  useApproveTask,
  useRejectTask,
  type InboxSubmission,
} from "@/api/hooks";
import {
  ScreenHeader,
  StatusPill,
  LoadingPanel,
  ErrorPanel,
  EmptyPanel,
  Field,
  SectionLabel,
  Tabs,
  useToast,
} from "@/components/ui";
import { useScreenBack } from "@/lib/backButton";
import { BackLink } from "@/components/BackLink";
import { ProofImage } from "@/components/tasks/ProofUpload";
import { RejectReasonSheet } from "@/components/tasks/RejectReasonSheet";
import { ReportsQueue } from "@/components/tasks/ReportsQueue";
import { TicketsQueue } from "@/components/owner/TicketsQueue";
import { REPORT_FILTERS, useAdminReports, type ReportFilter } from "@/api/reports";
import { openExternalLink } from "@/lib/openExternalLink";
import { OWNER_TICKET_FILTERS, useOwnerTickets, type OwnerTicketFilter } from "@/api/support";
import { haptic } from "@/lib/haptics";
import { submissionWho } from "@/lib/submissionWho";
import { t } from "@/i18n";

function reportFilter(v: string | null): ReportFilter {
  return (REPORT_FILTERS as readonly string[]).includes(v ?? "") ? (v as ReportFilter) : "open";
}

function ticketFilter(v: string | null): OwnerTicketFilter {
  return (OWNER_TICKET_FILTERS as readonly string[]).includes(v ?? "") ? (v as OwnerTicketFilter) : "open";
}

function SubmissionWho({ item, owner }: { item: InboxSubmission; owner: boolean }) {
  const who = submissionWho(item);
  const name = owner ? (
    <Link
      to={`/owner/users/${item.user_id}`}
      className="inbox-who-name"
      onClick={() => haptic.tap()}
    >
      {who.name}
    </Link>
  ) : (
    <span className="inbox-who-name">{who.name}</span>
  );
  return (
    <p className="inbox-who mt-0.5">
      {name}
      <span className="inbox-who-id">{who.idLabel}</span>
    </p>
  );
}

function SubmissionCard({
  item,
  owner,
  onDone,
}: {
  item: InboxSubmission;
  owner: boolean;
  onDone: () => void;
}) {
  const review = useReviewSubmission();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [reasonOpen, setReasonOpen] = useState(false);
  const toast = useToast();

  async function act(approve: boolean, rejectReason?: string, rejectNote?: string | null) {
    setBusy(approve ? "approve" : "reject");
    try {
      await review.mutateAsync({
        id: item.id,
        approve,
        note: approve ? note.trim() || null : rejectNote ?? null,
        rejectReason: approve ? null : rejectReason,
      });
      setReasonOpen(false);
      toast({ kind: approve ? "ok" : "info", title: approve ? t("inbox.approved") : t("inbox.rejected"), sub: `#${item.id}` });
      onDone();
    } catch (e) {
      toast({ kind: "danger", title: t("inbox.notSaved"), sub: e instanceof Error ? e.message : t("ui.error") });
    } finally {
      setBusy(null);
    }
  }

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.98 }}
      className="ui-cut space-y-3 p-4"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-mono text-[var(--text-dim)]">
            {t("inbox.submissionNo")}{item.id}{" "}{t("inbox.taskNo")}{item.task_id}
          </p>
          <SubmissionWho item={item} owner={owner} />
        </div>
        <StatusPill tone="live">{t("wallet.inReview")}</StatusPill>
      </div>

      {item.proof_text && (
        <div>
          <p className="ui-label mb-1">{t("inbox.proof")}</p>
          <p className="text-[13px] leading-relaxed whitespace-pre-wrap">{item.proof_text}</p>
        </div>
      )}

      {item.proof_url && (
        <button
          type="button"
          className="ui-btn secondary sm"
          onClick={() => openExternalLink(item.proof_url!)}
        >
          {t("inbox.openLink")}
        </button>
      )}

      {item.proof_image_id != null && <ProofImage proofId={item.proof_image_id} state={item.proof_image_state} />}

      {!item.proof_text && !item.proof_url && item.proof_image_id == null && (
        <p className="text-[12px] text-[var(--text-dim)]">{t("inbox.noProof")}</p>
      )}

      <Field label={t("inbox.modNote")}>
        <input
          className="ui-input sans"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={t("inbox.optional")}
          disabled={!!busy}
        />
      </Field>

      <div className="flex gap-2">
        <button
          type="button"
          className="ui-btn primary flex-1"
          disabled={!!busy}
          onClick={() => act(true)}
        >
          {busy === "approve" ? "…" : t("inbox.approve")}
        </button>
        <button
          type="button"
          className="ui-btn danger flex-1"
          disabled={!!busy}
          onClick={() => setReasonOpen(true)}
        >
          {busy === "reject" ? "…" : t("inbox.reject")}
        </button>
      </div>

      <RejectReasonSheet
        open={reasonOpen}
        kind="submission"
        initialNote={note.trim()}
        busy={busy === "reject"}
        onClose={() => setReasonOpen(false)}
        onConfirm={(reason, n) => act(false, reason, n)}
      />

      {review.isError && (
        <p className="text-[12px] text-[var(--danger)]">
          {review.error instanceof Error ? review.error.message : t("ui.error")}
        </p>
      )}
    </motion.div>
  );
}

export function Inbox() {
  useScreenBack("/");
  const { data: me, isLoading: meLoading } = useMe();
  const subs = usePendingSubmissions();
  const approvals = usePendingTaskApprovals();
  const approveTask = useApproveTask();
  const rejectTask = useRejectTask();
  const [rejectingTask, setRejectingTask] = useState<number | null>(null);
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const staff = !!(me?.is_owner || me?.is_admin);
  const owner = !!me?.is_owner;
  const reportsTab = staff && params.get("tab") === "reports";
  const ticketsTab = owner && params.get("tab") === "tickets";
  const reportStatus = reportFilter(params.get("status"));
  const ticketStatus = ticketFilter(params.get("status"));
  const reports = useAdminReports("open", staff, 1);
  const tickets = useOwnerTickets("open", owner, 1);

  const canModerate = me?.is_owner || me?.is_admin || me?.is_ambassador;

  if (meLoading || (!reportsTab && !ticketsTab && subs.isLoading)) {
    return <LoadingPanel label={t("inbox.opening")} />;
  }

  if (!canModerate) {
    return (
      <div className="space-y-4">
        <ScreenHeader eyebrow={t("inbox.manage")} title={t("inbox.moderation")} />
        <ErrorPanel message={t("inbox.noAccess")} />
        <BackLink />
      </div>
    );
  }

  if (!reportsTab && !ticketsTab && subs.isError) {
    return <ErrorPanel message={t("inbox.queueFailed")} />;
  }

  const list = subs.data || [];
  const pendingTasks = approvals.data || [];
  const showTaskQueue = me?.is_admin || me?.is_owner;
  const openReports = reports.data?.open_count ?? 0;
  const openTickets = tickets.data?.open_count ?? 0;

  const setInboxTab = (tab: "queue" | "reports" | "tickets") => {
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (tab === "reports" || tab === "tickets") n.set("tab", tab);
        else n.delete("tab");
        n.delete("status");
        return n;
      },
      { replace: true },
    );
  };

  const setReportStatus = (status: ReportFilter) => {
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        n.set("tab", "reports");
        if (status === "open") n.delete("status");
        else n.set("status", status);
        return n;
      },
      { replace: true },
    );
  };

  const setTicketStatus = (status: OwnerTicketFilter) => {
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        n.set("tab", "tickets");
        if (status === "open") n.delete("status");
        else n.set("status", status);
        return n;
      },
      { replace: true },
    );
  };

  const inboxTab = ticketsTab ? "tickets" : reportsTab ? "reports" : "queue";
  const tabItems = [
    { value: "queue" as const, label: t("inbox.tabQueue") },
    { value: "reports" as const, label: openReports ? `${t("inbox.tabReports")} · ${openReports}` : t("inbox.tabReports") },
    ...(owner
      ? [{ value: "tickets" as const, label: openTickets ? `${t("inbox.tabTickets")} · ${openTickets}` : t("inbox.tabTickets") }]
      : []),
  ];

  return (
    <div className="space-y-5">
      <ScreenHeader
        eyebrow={t("inbox.manage")}
        title={t("inbox.moderation")}
        action={
          ticketsTab ? (
            <StatusPill tone={openTickets ? "warn" : "ok"}>
              {openTickets} {t("inbox.ticketsOpen")}
            </StatusPill>
          ) : reportsTab ? (
            <StatusPill tone={openReports ? "warn" : "ok"}>
              {openReports} {t("inbox.reportsOpen")}
            </StatusPill>
          ) : (
            <StatusPill tone={list.length ? "live" : "ok"}>{list.length}{" "}{t("inbox.submissionsShort")}</StatusPill>
          )
        }
      />

      {staff && (
        <Tabs
          label={t("inbox.moderation")}
          items={tabItems}
          value={inboxTab}
          onChange={(v) => setInboxTab(v)}
        />
      )}

      {ticketsTab ? (
        <TicketsQueue status={ticketStatus} onStatus={setTicketStatus} />
      ) : reportsTab ? (
        <ReportsQueue status={reportStatus} onStatus={setReportStatus} />
      ) : (
        <>
      <div className="ui-cut hero p-4">
        <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">
          {t("inbox.rules")}</p>
      </div>

      {showTaskQueue && (
        <section className="space-y-3">
          <SectionLabel
            action={
              <StatusPill tone={pendingTasks.length ? "warn" : "neutral"}>
                {pendingTasks.length}{" "}{t("inbox.toApprove")}</StatusPill>
            }
          >
            {t("inbox.publications")}</SectionLabel>

          {approvals.isError && (
            <p className="ui-onbg text-[12px]">{t("inbox.pubUnavailable")}</p>
          )}

          {!approvals.isError && pendingTasks.length === 0 && (
            <p className="ui-onbg text-[12px]">{t("inbox.noPub")}</p>
          )}

          {pendingTasks.map((task) => (
            <div key={task.id} className="ui-cut space-y-3 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[14px] font-medium">{task.title}</p>
                  <p className="mt-1 line-clamp-2 text-[12px] text-[var(--text-dim)]">
                    {task.description}
                  </p>
                  <p className="mono mt-2 text-[11px] text-[var(--accent)]">
                    {Number(task.reward).toFixed(4)}{" "}{t("inbox.tonSlots")}{" "}{task.total_slots}
                  </p>
                </div>
                <StatusPill tone="warn">{t("wallet.pendingShort")}</StatusPill>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  className="ui-btn primary flex-1"
                  disabled={approveTask.isPending}
                  onClick={() =>
                    approveTask.mutate(task.id, {
                      onSuccess: () => toast({ kind: "ok", title: t("inbox.published"), sub: `#${task.id}` }),
                      onError: (e) => toast({ kind: "danger", title: t("inbox.approveFailed"), sub: e.message }),
                    })
                  }
                >
                  {t("inbox.approve")}</button>
                <button
                  type="button"
                  className="ui-btn danger flex-1"
                  disabled={rejectTask.isPending}
                  onClick={() => setRejectingTask(task.id)}
                >
                  {t("inbox.reject")}</button>
              </div>
            </div>
          ))}
          <RejectReasonSheet
            open={rejectingTask != null}
            kind="task"
            busy={rejectTask.isPending}
            onClose={() => setRejectingTask(null)}
            onConfirm={(reason, note) => {
              const id = rejectingTask;
              if (id == null) return;
              rejectTask.mutate(
                { taskId: id, reason, note },
                {
                  onSuccess: () => {
                    setRejectingTask(null);
                    toast({ kind: "info", title: t("inbox.taskRejected"), sub: `#${id}` });
                  },
                  onError: (e) => toast({ kind: "danger", title: t("inbox.rejectFailed"), sub: e.message }),
                },
              );
            }}
          />
        </section>
      )}

      <section className="space-y-3">
        <SectionLabel
          action={
            <StatusPill tone={subs.isFetching ? "live" : "neutral"}>
              {subs.isFetching ? t("home.syncing") : `${list.length}`}
            </StatusPill>
          }
        >
          {t("inbox.toReview")}</SectionLabel>

        {list.length === 0 && (
          <EmptyPanel
            title={t("inbox.empty")}
            body={t("inbox.emptySub")}
          />
        )}

        <AnimatePresence mode="popLayout">
          {list.map((item) => (
            <SubmissionCard key={item.id} item={item} owner={owner} onDone={() => subs.refetch()} />
          ))}
        </AnimatePresence>
      </section>
        </>
      )}

      <BackLink />
    </div>
  );
}
