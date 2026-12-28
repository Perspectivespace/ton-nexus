import { useState } from "react";
import { useReferrals, type ReferralInvitee, type ReferralsOut } from "@/api/hooks";
import { BackLink } from "@/components/BackLink";
import { IconCopy } from "@/components/icons";
import { Bar, Button, EmptyPanel, ErrorPanel, LoadingPanel, Panel, ScreenHeader, SectionLabel, Tag, useToast } from "@/components/ui";
import { fmtDate, fmtNum, t } from "@/i18n";
import { useScreenBack } from "@/lib/backButton";
import { haptic } from "@/lib/haptics";
import { copyText, invitePayload, openTelegramShare, rewardOn, telegramShareUrl } from "@/lib/referralShare";
import "@/styles/referrals.css";

const WHEN: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" };

function whenLabel(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : fmtDate(d, WHEN);
}

function friendName(row: ReferralInvitee) {
  return row.name || row.username || t("referrals.listHead");
}

function InviteBlock({ data }: { data: ReferralsOut }) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const hasUrl = !!data.invite_url;
  const payload = invitePayload(data.invite_url, data.ref_code);

  const copy = async () => {
    const ok = await copyText(payload);
    if (!ok) {
      toast({ kind: "danger", title: t("referrals.copyFailed") });
      return;
    }
    haptic.select();
    setCopied(true);
    toast({ title: t("referrals.copied") });
    window.setTimeout(() => setCopied(false), 2000);
  };

  const share = () => {
    haptic.tap();
    openTelegramShare(telegramShareUrl(data.invite_url, t("referrals.shareText"), data.ref_code));
  };

  return (
    <Panel className="p-4">
      <p className="ui-label">{t("referrals.inviteHead")}</p>
      {hasUrl ? (
        <p className="rf-link" data-testid="referral-url">
          {data.invite_url}
        </p>
      ) : (
        <>
          <p className="ui-sec mt-2">{t("referrals.noUrl")}</p>
          <p className="ui-label mt-3">{t("referrals.codeLabel")}</p>
          <p className="rf-link" data-testid="referral-code">
            {data.ref_code}
          </p>
        </>
      )}
      <div className="rf-actions">
        <Button kind="primary" block icon={<IconCopy size={18} />} onClick={() => void copy()}>
          {copied ? t("referrals.copied") : hasUrl ? t("referrals.copy") : t("referrals.copyCode")}
        </Button>
        <Button kind="secondary" block onClick={share}>
          {t("referrals.share")}
        </Button>
      </div>
    </Panel>
  );
}

function Summary({ data }: { data: ReferralsOut }) {
  return (
    <div className="rf-sum" aria-label={t("referrals.title")}>
      <div className="rf-sum-i">
        <p className="k">{t("referrals.statInvited")}</p>
        <p className="v ui-num">{fmtNum(data.total_invited)}</p>
      </div>
      <div className="rf-sum-i">
        <p className="k">{t("referrals.statRewarded")}</p>
        <p className="v ui-num">{fmtNum(data.rewarded_count)}</p>
      </div>
      <div className="rf-sum-i">
        <p className="k">{t("referrals.statEarned")}</p>
        <p className="v ui-num">
          {data.total_earned_ton}
          <span className="u">TON</span>
        </p>
      </div>
    </div>
  );
}

function FriendRow({ row, rewardTon }: { row: ReferralInvitee; rewardTon: string }) {
  const rewarded = row.status === "rewarded";
  const reached = !rewarded && row.progress_pct >= 100;
  const pct = Math.max(0, Math.min(100, Number(row.progress_pct) || 0));
  return (
    <li className="rf-row">
      <div className="rf-row-h">
        <div className="min-w-0">
          <p className="rf-name">{friendName(row)}</p>
          {row.username ? <span className="rf-user">@{row.username}</span> : null}
        </div>
        <span className="rf-when">{whenLabel(row.invited_at)}</span>
      </div>
      <div className="rf-meta">
        <span>{t("referrals.level", { n: row.level })}</span>
        {!rewarded && !reached ? <span className="ui-num">{t("referrals.progress", { current: fmtNum(row.xp_current), target: fmtNum(row.xp_target) })}</span> : null}
      </div>
      {rewarded ? (
        <p className="rf-got">{t("referrals.rewarded", { ton: row.awarded_ton || rewardTon })}</p>
      ) : reached ? (
        <Tag tone="amber">{t("referrals.reached")}</Tag>
      ) : (
        <Bar value={pct / 100} tone="neon" label={friendName(row)} />
      )}
    </li>
  );
}

export function ReferralsView({
  status,
  data,
}: {
  status: "loading" | "error" | "ready";
  data?: ReferralsOut;
}) {
  const on = data ? rewardOn(data.reward_ton) : false;
  return (
    <div className="space-y-5">
      <ScreenHeader eyebrow={t("nav.profile")} title={t("referrals.title")} action={<BackLink to="/wallet" label={t("nav.profile")} />} />
      {status === "loading" && <LoadingPanel />}
      {status === "error" && <ErrorPanel message={t("referrals.loadFailed")} />}
      {status === "ready" && data ? (
        <>
          <Summary data={data} />
          <InviteBlock data={data} />
          <section className="space-y-2" aria-label={t("referrals.listHead")}>
            <SectionLabel>{t("referrals.listHead")}</SectionLabel>
            {data.invitees.length === 0 ? (
              <EmptyPanel title={t("referrals.emptyTitle")} body={on ? t("referrals.emptyBody") : t("referrals.emptyBodyOff")} />
            ) : (
              <ul className="rf-list">
                {data.invitees.map((row) => (
                  <FriendRow key={row.id} row={row} rewardTon={data.reward_ton} />
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}

/** Профиль → приглашения. Цифры и список только из GET /api/v1/referrals. */
export function Referrals() {
  useScreenBack("/wallet");
  const q = useReferrals();
  const status = q.isError ? "error" : q.data ? "ready" : "loading";
  return <ReferralsView status={status} data={q.data} />;
}
