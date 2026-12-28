import { Link } from "react-router-dom";
import { useReferrals } from "@/api/hooks";
import { IconChevron, IconGift } from "@/components/icons";
import { Panel } from "@/components/ui";
import { t } from "@/i18n";
import { haptic } from "@/lib/haptics";
import { rewardOn } from "@/lib/referralShare";

/** Компактная карточка в Профиле: живая награда, счётчики и переход на /referrals. */
export function ReferralCard() {
  const q = useReferrals();
  const data = q.data;
  const on = data ? rewardOn(data.reward_ton) : false;
  const sub = !data
    ? t("referrals.cardHint")
    : on
      ? t("referrals.cardReward", { ton: data.reward_ton, level: data.target_level })
      : t("referrals.cardOff");
  return (
    <Link to="/referrals" className="rf-card" aria-label={t("referrals.cardOpen")} onClick={() => haptic.tap()}>
      <Panel className="p-4">
        <div className="rf-card-h">
          <div className="min-w-0 flex-1">
            <p className="rf-card-t">
              <IconGift size={18} className="mr-2 inline align-[-3px]" />
              {t("referrals.cardTitle")}
            </p>
            <p className="rf-card-sub">{sub}</p>
            {data ? (
              <p className="rf-card-meta">{t("referrals.cardCounts", { invited: data.total_invited, rewarded: data.rewarded_count })}</p>
            ) : null}
          </div>
          <span className="rf-card-go" aria-hidden>
            <IconChevron size={18} />
          </span>
        </div>
      </Panel>
    </Link>
  );
}
