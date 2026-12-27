import { useState } from "react";
import {
  OWNER_TICKET_FILTERS,
  TICKET_REPLY_MAX,
  parseOwnerTicketConflict,
  parseTicketError,
  useOwnerTicketClose,
  useOwnerTicketReply,
  useOwnerTickets,
  type OwnerTicketFilter,
  type OwnerTicketItem,
} from "@/api/support";
import { EmptyPanel, ErrorPanel, Field, LoadingPanel, StatusPill, useToast } from "@/components/ui";
import { fmtDate, t, type Key } from "@/i18n";
import "@/styles/support.css";

const FILTER_KEY: Record<OwnerTicketFilter, Key> = {
  open: "inbox.ticketFilter.open",
  answered: "inbox.ticketFilter.answered",
  closed: "inbox.ticketFilter.closed",
  all: "inbox.ticketFilter.all",
};

const STATUS_KEY: Record<string, Key> = {
  open: "inbox.ticketStatus.open",
  answered: "inbox.ticketStatus.answered",
  closed: "inbox.ticketStatus.closed",
};

const CAT_KEY: Record<string, Key> = {
  bug: "support.cat.bug",
  payment: "support.cat.payment",
  idea: "support.cat.idea",
  other: "support.cat.other",
};

const WHEN: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };

function who(item: OwnerTicketItem): string {
  const a = item.author;
  if (a?.username) return `@${a.username}`;
  if (a?.display_name) return a.display_name;
  if (a?.id != null) return `#${a.id}`;
  return "—";
}

function TicketCard({ item, onDone }: { item: OwnerTicketItem; onDone: () => void }) {
  const reply = useOwnerTicketReply();
  const close = useOwnerTicketClose();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"reply" | "close" | null>(null);
  const toast = useToast();
  const canAct = item.status === "open" || item.status === "answered";
  const tone = item.status === "open" ? "warn" : item.status === "answered" ? "ok" : "neutral";

  async function sendReply() {
    const body = text.trim();
    if (!body) return;
    setBusy("reply");
    try {
      await reply.mutateAsync({ id: item.id, text: body, expectedStatus: item.status });
      setText("");
      toast({ kind: "ok", title: t("inbox.ticketReplied"), sub: `#${item.id}` });
      onDone();
    } catch (e) {
      const conflict = parseOwnerTicketConflict(e);
      if (conflict) {
        toast({ kind: "info", title: t("inbox.ticketConflict"), sub: conflict.message || t("inbox.ticketConflictSub") });
        onDone();
        return;
      }
      const err = parseTicketError(e);
      toast({ kind: "danger", title: t("inbox.ticketReplyFailed"), sub: err.message || t("ui.error") });
    } finally {
      setBusy(null);
    }
  }

  async function sendClose() {
    setBusy("close");
    try {
      await close.mutateAsync(item.id);
      toast({ kind: "info", title: t("inbox.ticketClosed"), sub: `#${item.id}` });
      onDone();
    } catch (e) {
      const conflict = parseOwnerTicketConflict(e);
      if (conflict) {
        toast({ kind: "info", title: t("inbox.ticketConflict"), sub: conflict.message || t("inbox.ticketConflictSub") });
        onDone();
        return;
      }
      toast({
        kind: "danger",
        title: t("inbox.ticketCloseFailed"),
        sub: e instanceof Error ? e.message : t("ui.error"),
      });
    } finally {
      setBusy(null);
    }
  }

  return (
    <article className="ui-cut space-y-3 p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-mono text-[var(--text-dim)]">
            {t("inbox.ticketNo")}
            {item.id}
          </p>
          <p className="mt-1 text-[14px] font-medium leading-snug">
            {CAT_KEY[item.category] ? t(CAT_KEY[item.category]) : item.category}
          </p>
        </div>
        <StatusPill tone={tone}>{STATUS_KEY[item.status] ? t(STATUS_KEY[item.status]) : item.status}</StatusPill>
      </div>

      <dl className="rp-meta">
        <div>
          <dt>{t("inbox.ticketAuthor")}</dt>
          <dd>{who(item)}</dd>
        </div>
        <div>
          <dt>{t("inbox.ticketWhen")}</dt>
          <dd>{fmtDate(item.created_at, WHEN)}</dd>
        </div>
      </dl>

      <div>
        <p className="ui-label mb-1">{t("inbox.ticketBody")}</p>
        <p className="text-[13px] leading-relaxed whitespace-pre-wrap">{item.message}</p>
      </div>

      {item.has_screenshot && <p className="text-[12px] text-[var(--text-dim)]">{t("inbox.ticketShot")}</p>}

      {item.reply_text && (
        <div className="sp-reply">
          <p className="sp-reply-k">
            {t("inbox.ticketReplyHistory")}
            {item.replied_at ? <span> · {fmtDate(item.replied_at, WHEN)}</span> : null}
          </p>
          <p className="sp-reply-t">{item.reply_text}</p>
        </div>
      )}

      {canAct && (
        <>
          <Field label={t("inbox.ticketReplyLabel")}>
            <textarea
              className="ui-input sans"
              rows={3}
              value={text}
              maxLength={TICKET_REPLY_MAX}
              onChange={(e) => setText(e.target.value)}
              placeholder={t("inbox.ticketReplyPh")}
              disabled={!!busy}
            />
          </Field>
          <div className="flex gap-2">
            <button
              type="button"
              className="ui-btn primary flex-1"
              disabled={!!busy || !text.trim()}
              onClick={() => void sendReply()}
            >
              {busy === "reply" ? "…" : t("inbox.ticketSend")}
            </button>
            <button type="button" className="ui-btn secondary flex-1" disabled={!!busy} onClick={() => void sendClose()}>
              {busy === "close" ? "…" : t("inbox.ticketClose")}
            </button>
          </div>
        </>
      )}
    </article>
  );
}

/** Очередь тикетов в «Модерации»: только владелец. */
export function TicketsQueue({
  status,
  onStatus,
}: {
  status: OwnerTicketFilter;
  onStatus: (s: OwnerTicketFilter) => void;
}) {
  const tickets = useOwnerTickets(status, true);

  if (tickets.isLoading) return <LoadingPanel label={t("inbox.opening")} />;
  if (tickets.isError) return <ErrorPanel message={t("inbox.ticketsFailed")} />;

  const data = tickets.data;
  const list = data?.items ?? [];

  return (
    <section className="space-y-3">
      <p className="ui-onbg text-[12px] leading-relaxed">{t("inbox.ticketsHint")}</p>
      <button
        type="button"
        className="ui-btn secondary block"
        disabled={tickets.isFetching}
        onClick={() => void tickets.refetch()}
      >
        {tickets.isFetching ? t("inbox.ticketsRefreshing") : t("inbox.ticketsRefresh")}
      </button>

      <div className="rp-filters" role="tablist" aria-label={t("inbox.tickets")}>
        {OWNER_TICKET_FILTERS.map((f) => (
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

      {list.length === 0 && <EmptyPanel title={t("inbox.ticketsEmpty")} body={t("inbox.ticketsEmptySub")} />}

      {list.map((item) => (
        <TicketCard
          key={`${item.id}-${item.status}-${item.updated_at}`}
          item={item}
          onDone={() => {
            void tickets.refetch();
          }}
        />
      ))}

      {data && data.total > data.items.length && (
        <p className="ui-onbg text-[12px]">{t("inbox.ticketsMore", { n: data.items.length, total: data.total })}</p>
      )}
    </section>
  );
}
