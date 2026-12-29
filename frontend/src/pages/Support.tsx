import { useEffect, useId, useRef, useState } from "react";
import {
  TICKET_CATEGORIES,
  TICKET_MAX,
  TICKET_MIN,
  checkScreenshot,
  parseTicketError,
  useCreateTicket,
  useSupportTickets,
  type TicketCategory,
  type TicketErr,
  type TicketItem,
} from "@/api/support";
import { BackLink } from "@/components/BackLink";
import { IconAlert, IconClose, IconSupport } from "@/components/icons";
import { Button, EmptyPanel, ErrorPanel, Field, LoadingPanel, Panel, ScreenHeader, SectionLabel, Tag, useToast, type Tone } from "@/components/ui";
import { useScreenBack } from "@/lib/backButton";
import { haptic } from "@/lib/haptics";
import { compressImageForUpload } from "@/lib/compressImage";
import { fmtDate, fmtNum, t, tp, type Key } from "@/i18n";
import "@/styles/support.css";

const CAT_KEY: Record<TicketCategory, Key> = {
  bug: "support.cat.bug",
  payment: "support.cat.payment",
  idea: "support.cat.idea",
  other: "support.cat.other",
};
const STATUS: Record<string, { key: Key; tone: Tone }> = {
  open: { key: "support.st.open", tone: "neon" },
  answered: { key: "support.st.answered", tone: "ok" },
  closed: { key: "support.st.closed", tone: "neutral" },
};
const WHEN: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };

export const catLabel = (c: string) => (c in CAT_KEY ? t(CAT_KEY[c as TicketCategory]) : c);

/** Текст ошибки отправки для игрока: известные коды сервера — своими словами, остальное — общий текст */
export function ticketErrorText(e: TicketErr): string {
  switch (e.code) {
    case "too_soon":
      return t("support.errTooSoon");
    case "daily_limit":
      return t("support.errDaily");
    case "too_large":
      return t("support.shotTooLarge");
    case "bad_type":
    case "type_mismatch":
      return t("support.shotBadType");
    case "empty_file":
      return t("support.shotEmpty");
    case "bad_message":
      return t("support.tooShort", { min: TICKET_MIN });
    case "network":
      return t("support.errNetwork");
    default:
      return t("support.errGeneric");
  }
}

const SHOT_ERR: Record<string, Key> = { bad_type: "support.shotBadType", too_large: "support.shotTooLarge", empty_file: "support.shotEmpty" };

const fmtSize = (b: number) => (b >= 1024 * 1024 ? `${(b / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

export interface SupportFormProps {
  /** начальные значения — для тестов и скриншотов */
  initial?: { category?: TicketCategory | null; message?: string; error?: TicketErr | null };
}

/** Форма обращения: тема (2×2), текст 5–2000, необязательный скриншот, понятные ошибки */
export function SupportForm({ initial }: SupportFormProps) {
  const create = useCreateTicket();
  const toast = useToast();
  const [category, setCategory] = useState<TicketCategory | null>(initial?.category ?? null);
  const [message, setMessage] = useState(initial?.message ?? "");
  const [shot, setShot] = useState<File | null>(null);
  const [shotErr, setShotErr] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<TicketErr | null>(initial?.error ?? null);
  const fileRef = useRef<HTMLInputElement>(null);
  const ids = useId();

  useEffect(() => {
    if (!shot || typeof URL.createObjectURL !== "function") return setPreview(null);
    const url = URL.createObjectURL(shot);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [shot]);

  const len = message.trim().length;
  const long = len > TICKET_MAX;
  const why = !category
    ? t("support.pickCategory")
    : len < TICKET_MIN
      ? t("support.tooShort", { min: TICKET_MIN })
      : long
        ? t("support.tooLong", { max: fmtNum(TICKET_MAX) })
        : null;
  const busy = create.isPending;

  const pick = (f: File | null) => {
    setError(null);
    if (!f) return;
    const bad = checkScreenshot(f);
    if (bad) {
      haptic.error();
      setShot(null);
      setShotErr(t(SHOT_ERR[bad]));
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    if (fileRef.current) fileRef.current.value = "";
    void compressImageForUpload(f, { tooLargeMessage: t("ui.fileTooLarge") })
      .then((ready) => {
        const stillBad = checkScreenshot(ready);
        if (stillBad) {
          haptic.error();
          setShot(null);
          setShotErr(stillBad === "too_large" ? t("ui.fileTooLarge") : t(SHOT_ERR[stillBad]));
          return;
        }
        setShot(ready);
        setShotErr(null);
      })
      .catch(() => {
        haptic.error();
        setShot(null);
        setShotErr(t("ui.fileTooLarge"));
      });
  };

  async function submit() {
    if (!category || why) return;
    setError(null);
    try {
      const r = await create.mutateAsync({ category, message, screenshot: shot });
      toast({ kind: "ok", title: t("support.sent", { id: r.id }), sub: t("support.sentSub") });
      setMessage("");
      setCategory(null);
      setShot(null);
    } catch (e) {
      setError(parseTicketError(e));
    }
  }

  const rate = error && error.status === 429;
  return (
    <Panel className="sp-form p-4">
      <p className="ui-sec">{t("support.lead")}</p>

      <div className="sp-blk">
        <p className="ui-flabel sp-k" id={`${ids}-cat`}>
          {t("support.category")}
        </p>
        <div className="sp-cats" role="radiogroup" aria-labelledby={`${ids}-cat`}>
          {TICKET_CATEGORIES.map((c) => (
            <button
              key={c}
              type="button"
              role="radio"
              aria-checked={category === c}
              className={`sp-cat${category === c ? " on" : ""}`}
              disabled={busy}
              onClick={() => {
                haptic.select();
                setCategory(c);
                setError(null);
              }}
            >
              <i className="d" aria-hidden />
              <span>{t(CAT_KEY[c])}</span>
            </button>
          ))}
        </div>
      </div>

      <Field
        label={t("support.message")}
        error={long ? t("support.tooLong", { max: fmtNum(TICKET_MAX) }) : undefined}
        hint={
          <span className="sp-count">
            <span>{len > 0 && len < TICKET_MIN ? t("support.tooShort", { min: TICKET_MIN }) : ""}</span>
            <span className="ui-num">{t("support.counter", { n: fmtNum(len), max: fmtNum(TICKET_MAX) })}</span>
          </span>
        }
      >
        <textarea
          className="ui-input sans sp-ta"
          rows={5}
          value={message}
          placeholder={t("support.placeholder")}
          disabled={busy}
          aria-invalid={long || undefined}
          onChange={(e) => {
            setMessage(e.target.value);
            if (error && error.status !== 429) setError(null);
          }}
        />
      </Field>

      <div className="sp-blk">
        <p className="ui-flabel sp-k">{t("support.shot")}</p>
        {shot ? (
          <div className="sp-shot">
            {preview ? <img src={preview} alt="" className="sp-thumb" /> : <span className="sp-thumb" aria-hidden />}
            <span className="sp-shot-m">
              <span className="sp-shot-n">{shot.name}</span>
              <span className="sp-shot-s ui-num">{fmtSize(shot.size)}</span>
            </span>
            <button type="button" className="sp-x" aria-label={t("support.shotRemove")} disabled={busy} onClick={() => setShot(null)}>
              <IconClose size={18} />
            </button>
          </div>
        ) : (
          <label className={`sp-pick${shotErr ? " err" : ""}`}>
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sp-file"
              disabled={busy}
              onChange={(e) => pick(e.target.files?.[0] ?? null)}
            />
            <span className="sp-pick-t">{t("support.shotAdd")}</span>
            <span className="sp-pick-s">{t("support.shotHint")}</span>
          </label>
        )}
        {shotErr && (
          <p className="ui-fhint err" role="alert">
            {shotErr}
          </p>
        )}
      </div>

      {error && (
        <div className={`sp-err${rate ? " rate" : ""}`} role="alert">
          <IconAlert size={18} />
          <span>
            <b>{t("support.errTitle")}</b>
            {ticketErrorText(error)}
          </span>
        </div>
      )}

      <div className="sp-blk">
        <span className="ui-spill block">
          <Button kind="primary" size="lg" block icon={<IconSupport size={20} />} disabled={busy || !!why} aria-describedby={why ? `${ids}-why` : undefined} onClick={submit}>
            {busy ? t("support.sending") : t("support.send")}
          </Button>
        </span>
        {why && (
          <p id={`${ids}-why`} className="ui-sec !text-[12px] !leading-[16px]">
            {why}
          </p>
        )}
      </div>
    </Panel>
  );
}

/** Одно обращение: тема, номер, дата, статус; текст; ответ поддержки, если есть */
export function TicketCard({ it }: { it: TicketItem }) {
  const st = STATUS[it.status] ?? { key: null, tone: "neutral" as Tone };
  return (
    <li className="sp-tk">
      <div className="sp-tk-hd">
        <span className="sp-tk-cat">{catLabel(it.category)}</span>
        <Tag tone={st.tone}>{st.key ? t(st.key) : it.status}</Tag>
      </div>
      <p className="sp-tk-meta">
        <span className="ui-num">#{it.id}</span> · {fmtDate(it.created_at, WHEN)}
        {it.has_screenshot ? ` · ${t("support.withShot")}` : ""}
      </p>
      <p className="sp-tk-msg">{it.message}</p>
      {it.reply_text ? (
        <div className="sp-reply">
          <p className="sp-reply-k">
            {t("support.reply")}
            {it.replied_at ? <span> · {fmtDate(it.replied_at, WHEN)}</span> : null}
          </p>
          <p className="sp-reply-t">{it.reply_text}</p>
        </div>
      ) : null}
    </li>
  );
}

/** Список последних обращений (чистый вид — для тестов и скриншотов) */
export function TicketList({ items }: { items: TicketItem[] }) {
  if (!items.length) return <EmptyPanel title={t("support.empty")} body={t("support.emptySub")} />;
  return (
    <Panel className="p-0">
      <ul className="sp-list">
        {items.map((it) => (
          <TicketCard key={it.id} it={it} />
        ))}
      </ul>
    </Panel>
  );
}

/**
 * «Поддержка» (/support) — из «Профиля»: форма обращения и последние 20 обращений игрока.
 * Сами обращения уходят в закрытый чат команды; ответ приходит сообщением бота и виден здесь.
 */
export function Support() {
  useScreenBack("/wallet");
  const list = useSupportTickets();
  const items = list.data ?? [];
  return (
    <div className="space-y-5">
      <ScreenHeader eyebrow={t("nav.profile")} title={t("support.title")} action={<BackLink to="/wallet" label={t("nav.profile")} />} />
      <SupportForm />
      <section className="space-y-2" aria-label={t("support.mine")}>
        <SectionLabel action={items.length ? <span className="ui-label ui-onbg">{tp("support.mineCount", items.length)}</span> : undefined}>
          {t("support.mine")}
        </SectionLabel>
        {list.isLoading ? (
          <LoadingPanel />
        ) : list.error ? (
          <ErrorPanel message={t("support.loadFailed")} />
        ) : (
          <TicketList items={items} />
        )}
      </section>
    </div>
  );
}
