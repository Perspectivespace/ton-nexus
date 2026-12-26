import { useState } from "react";
import { Link } from "react-router-dom";
import {
  REPORT_FILTERS,
  REPORT_NOTE_MAX,
  useAdminReports,
  useResolveReport,
  type ReportFilter,
  type ReportItem,
  type ReportUserBrief,
} from "@/api/reports";
import { EmptyPanel, ErrorPanel, Field, LoadingPanel, StatusPill, useToast } from "@/components/ui";
import { fmtDate, t, type Key } from "@/i18n";

const FILTER_KEY: Record<ReportFilter, Key> = {
  open: "inbox.reportFilter.open",
  accepted: "inbox.reportFilter.accepted",
  rejected: "inbox.reportFilter.rejected",
  all: "inbox.reportFilter.all",
};

const STATUS_KEY: Record<string, Key> = {
  open: "inbox.reportStatus.open",
  accepted: "inbox.reportStatus.accepted",
  rejected: "inbox.reportStatus.rejected",
};

const REASON_KEY: Record<string, Key> = {
  spam: "inbox.reportReason.spam",
  scam: "inbox.reportReason.scam",
  mismatch: "inbox.reportReason.mismatch",
  unsafe: "inbox.reportReason.unsafe",
  prohibited: "inbox.reportReason.prohibited",
  other: "inbox.reportReason.other",
};

const WHEN: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };

function who(u: ReportUserBrief | null): string {
  if (!u) return "—";
  if (u.username) return `@${u.username}`;
  if (u.first_name) return u.first_name;
  return `#${u.id}`;
}

function reasonLabel(item: ReportItem): string {
  const key = REASON_KEY[item.reason];
  return key ? t(key) : item.reason_label || item.reason;
}

function ReportCard({ item, onDone }: { item: ReportItem; onDone: () => void }) {
  const resolve = useResolveReport();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"accepted" | "rejected" | null>(null);
  const toast = useToast();
  const open = item.status === "open";

  async function act(decision: "accepted" | "rejected") {
    setBusy(decision);
    try {
      await resolve.mutateAsync({ id: item.id, decision, note: note.trim() || null });
      toast({
        kind: decision === "accepted" ? "ok" : "info",
        title: decision === "accepted" ? t("inbox.reportAccepted") : t("inbox.reportRejected"),
        sub: `#${item.id}`,
      });
      onDone();
    } catch (e) {
      toast({
        kind: "danger",
        title: t("inbox.reportResolveFailed"),
        sub: e instanceof Error ? e.message : t("ui.error"),
      });
    } finally {
      setBusy(null);
    }
  }

  const tone = item.status === "open" ? "warn" : item.status === "accepted" ? "ok" : "neutral";

  return (
    <article className="ui-cut space-y-3 p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-mono text-[var(--text-dim)]">
            {t("inbox.reportNo")}
            {item.id}
          </p>
          <p className="mt-1 text-[14px] font-medium leading-snug">{reasonLabel(item)}</p>
        </div>
        <StatusPill tone={tone}>{STATUS_KEY[item.status] ? t(STATUS_KEY[item.status]) : item.status}</StatusPill>
      </div>

      <dl className="rp-meta">
        <div>
          <dt>{t("inbox.reportTask")}</dt>
          <dd>
            <Link to={`/tasks/${item.task_id}`} className="rp-task-link">
              #{item.task_id}
              {item.task_title ? ` · ${item.task_title}` : ""}
            </Link>
          </dd>
        </div>
        <div>
          <dt>{t("inbox.reportAuthor")}</dt>
          <dd>{who(item.author)}</dd>
        </div>
        <div>
          <dt>{t("inbox.reportWho")}</dt>
          <dd>{who(item.reporter)}</dd>
        </div>
        <div>
          <dt>{t("inbox.reportWhen")}</dt>
          <dd>{fmtDate(item.created_at, WHEN)}</dd>
        </div>
      </dl>

      {item.comment && (
        <div>
          <p className="ui-label mb-1">{t("inbox.reportComment")}</p>
          <p className="text-[13px] leading-relaxed whitespace-pre-wrap">{item.comment}</p>
        </div>
      )}

      {item.resolution_note && (
        <div>
          <p className="ui-label mb-1">{t("inbox.reportNote")}</p>
          <p className="text-[13px] leading-relaxed whitespace-pre-wrap">{item.resolution_note}</p>
        </div>
      )}

      {open && (
        <>
          <Field label={t("inbox.reportNote")}>
            <textarea
              className="ui-input sans"
              rows={2}
              value={note}
              maxLength={REPORT_NOTE_MAX}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t("inbox.reportNotePh")}
              disabled={!!busy}
            />
          </Field>
          <div className="flex gap-2">
            <button type="button" className="ui-btn primary flex-1" disabled={!!busy} onClick={() => void act("accepted")}>
              {busy === "accepted" ? "…" : t("inbox.reportAccept")}
            </button>
            <button type="button" className="ui-btn danger flex-1" disabled={!!busy} onClick={() => void act("rejected")}>
              {busy === "rejected" ? "…" : t("inbox.reportReject")}
            </button>
          </div>
        </>
      )}
    </article>
  );
}

/** Очередь жалоб в «Модерации»: только владелец и админы. */
export function ReportsQueue({
  status,
  onStatus,
}: {
  status: ReportFilter;
  onStatus: (s: ReportFilter) => void;
}) {
  const reports = useAdminReports(status, true);

  if (reports.isLoading) return <LoadingPanel label={t("inbox.opening")} />;
  if (reports.isError) return <ErrorPanel message={t("inbox.reportsFailed")} />;

  const data = reports.data;
  const list = data?.items ?? [];

  return (
    <section className="space-y-3">
      <div className="rp-filters" role="tablist" aria-label={t("inbox.reports")}>
        {REPORT_FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            role="tab"
            aria-selected={status === f}
            className={`rp-filter${status === f ? " on" : ""}`}
            onClick={() => onStatus(f)}
          >
            {t(FILTER_KEY[f])}
          </button>
        ))}
      </div>

      {list.length === 0 && <EmptyPanel title={t("inbox.reportsEmpty")} body={t("inbox.reportsEmptySub")} />}

      {list.map((item) => (
        <ReportCard
          key={item.id}
          item={item}
          onDone={() => {
            void reports.refetch();
          }}
        />
      ))}

      {data && data.total > data.items.length && (
        <p className="ui-onbg text-[12px]">{t("inbox.reportsMore", { n: data.items.length, total: data.total })}</p>
      )}

      {reports.isFetching && !reports.isLoading && (
        <p className="text-[12px] text-[var(--text-dim)]">{t("home.syncing")}</p>
      )}
    </section>
  );
}
