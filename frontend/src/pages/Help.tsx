import { useId, useState, type ReactNode } from "react";
import { useHelpFacts, useMe, useMinerUpgradePreview, useReleaseHistory, useWheelStatus, type HelpFacts, type WheelStatus } from "@/api/hooks";
import type { MinerUpgradePreviewOut } from "@/api/types";
import { MinerStatSchema } from "@/components/MinerStatSchema";
import type { PlayerRelease } from "@/components/WhatsNewCard";
import { BackLink } from "@/components/BackLink";
import { IconAlert, IconChevron, IconGamepad, IconGift, IconKey, IconLevel, IconReactor, IconRefresh, IconSpark, IconSupport, IconTasks, IconWallet } from "@/components/icons";
import { List, ListRow, LoadingPanel, Num, Panel, ScreenHeader } from "@/components/ui";
import { t, type Key } from "@/i18n";
import { fillTimeout } from "@/lib/helpDuration";
import { useLangStore } from "@/i18n/core";
import { useScreenBack } from "@/lib/backButton";
import { haptic } from "@/lib/haptics";
import "@/styles/help.css";

/**
 * «Честное выполнение» выключено. Блок включается вместе со штрафом и «Честностью»:
 * пока игрок их не видит, текст не показываем.
 */
export const SHOW_FAIR_PLAY = false;

/** Роль «амбассадор» в интерфейсе — не админ и не владелец: у тех другие права, и этот текст им врёт. */
export function isAmbassadorRole(me: { is_ambassador?: boolean; is_admin?: boolean; is_owner?: boolean } | null | undefined) {
  return !!me?.is_ambassador && !me.is_admin && !me.is_owner;
}

export type HelpSection = "balance" | "miner" | "arena" | "tasks" | "amb" | "ads" | "level" | "invite" | "device" | "history";

/** Открыт по умолчанию — «Баланс»: про деньги спрашивают чаще всего. Открыт всегда один раздел или ни одного. */
export const DEFAULT_OPEN: HelpSection = "balance";

type Vars = ReturnType<typeof amounts>;

/** Лимит больше 0 — строку показываем; 0, пусто или мусор — лимит выключен, строки нет. */
function on(x: string | number | undefined | null): string {
  if (x === undefined || x === null || x === "") return "";
  return Number(x) > 0 ? String(x) : "";
}

function amounts(facts: HelpFacts, lang: "ru" | "en") {
  const price = facts.ads.price_per_day;
  return {
    depositMin: facts.deposit.min_ton,
    depositMax: facts.deposit.max_ton,
    withdrawMin: facts.withdraw.min_ton,
    withdrawMax: on(facts.withdraw.max_per_request_ton),
    withdrawDaily: on(facts.withdraw.daily_per_user_ton),
    withdrawPause: on(facts.withdraw.cooldown_hours),
    /* старый сервер без поля — прежний текст про привязанный кошелёк */
    linkedOnly: facts.withdraw.linked_wallet_only === false ? 0 : 1,
    stake: facts.arena.stake_ton,
    arenaFee: facts.arena.commission_percent,
    fillTimeout: fillTimeout(facts.arena.fill_timeout_s, lang),
    visitReward: facts.visit.reward_ton,
    visitFee: facts.visit.commission_percent,
    adLevel: String(facts.ads.min_level),
    adMinDays: String(facts.ads.min_days),
    adMaxDays: String(facts.ads.max_days),
    priceLine: price.line ?? "",
    priceBanner: price.banner ?? "",
    priceNeon: price.neon ?? "",
    priceFacade: price.facade_screen ?? "",
  };
}

const STATS = ["power", "capacity", "acceleration", "luck", "stability"] as const;

function minerReady(m: HelpFacts["miner"]): m is NonNullable<HelpFacts["miner"]> {
  if (!m || !m.base_rate_ton_per_hour || !m.boost_base_ton || !m.boost_step_ton || !m.boost_chance_percent) return false;
  if (!Number.isFinite(m.level_max) || m.level_max <= 0 || !m.caps) return false;
  return STATS.every((k) => Number.isFinite(m.caps[k]));
}

function dailyReady(d: HelpFacts["daily"]): d is NonNullable<HelpFacts["daily"]> {
  return !!d && Array.isArray(d.days) && d.days.length === 7 && d.days.every((x) => !!x) && !!d.week_total_ton;
}

function referralReady(r: HelpFacts["referral"]): r is NonNullable<HelpFacts["referral"]> {
  return !!r && r.reward_ton !== undefined && r.reward_ton !== "" && Number.isFinite(Number(r.reward_ton)) && Number.isFinite(r.target_level) && r.target_level >= 2;
}

/* ── кирпичики раздела: шаги, строки «метка — значение», подзаголовок, заметка ── */

function Steps({ items }: { items: (string | false | null | undefined)[] }) {
  const list = items.filter(Boolean) as string[];
  if (!list.length) return null;
  /* один шаг — не список: «01» без «02» выглядит как обрыв */
  if (list.length === 1) return <p className="hp-lead">{list[0]}</p>;
  return (
    <ol className="hp-steps">
      {list.map((s, i) => (
        <li key={i}>
          <span className="n" aria-hidden>
            {String(i + 1).padStart(2, "0")}
          </span>
          <span className="tx">{s}</span>
        </li>
      ))}
    </ol>
  );
}

type KvRow = [label: string, value: ReactNode] | false | null | undefined;

/** «5–30», «1–30»: тире между числами не переносим */
const joinRange = (v: ReactNode) => (typeof v === "string" ? v.replace(/(\d)–(\d)/g, "$1\u2060–\u2060$2") : v);

function Kv({ rows }: { rows: KvRow[] }) {
  const list = rows.filter(Boolean) as [string, ReactNode][];
  if (!list.length) return null;
  return (
    <dl className="hp-kv">
      {list.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{joinRange(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Сумма в строке «метка — значение»: моно-шрифт, единица мельче */
const Ton = ({ v }: { v: string }) => (
  <span className="hp-ton">
    <span className="ui-num">{v}</span> TON
  </span>
);

const Rate = ({ v }: { v: string }) => (
  <span className="hp-ton">
    <span className="ui-num">{v}</span> {t("help.minerRateUnit")}
  </span>
);

const Head = ({ children }: { children: ReactNode }) => <p className="hp-head">{children}</p>;
const Lead = ({ children }: { children: ReactNode }) => <p className="hp-lead">{children}</p>;
const Note = ({ children, warn }: { children: ReactNode; warn?: boolean }) => (
  <p className={warn ? "hp-note warn" : "hp-note"}>
    {warn ? <IconAlert size={16} /> : null}
    <span>{children}</span>
  </p>
);
const Dots = ({ items }: { items: string[] }) => (
  <ul className="hp-dots">
    {items.map((s) => (
      <li key={s}>{s}</li>
    ))}
  </ul>
);

function Kind({ name, tag, buy, children }: { name: string; tag: string; buy?: boolean; children: ReactNode }) {
  return (
    <div className="hp-kind">
      <div className="hp-kind-hd">
        <span className="nm">{name}</span>
        <span className={buy ? "hp-chip amber" : "hp-chip"}>{tag}</span>
      </div>
      {children}
    </div>
  );
}

/* ── аккордеон ── */

function Section({
  id,
  icon,
  title,
  sub,
  open,
  onToggle,
  children,
}: {
  id: HelpSection;
  icon: ReactNode;
  title: string;
  sub: string;
  open: boolean;
  onToggle: (id: HelpSection) => void;
  children: ReactNode;
}) {
  const uid = useId();
  return (
    <Panel cut="s" lift={false} className={open ? "hp-acc on" : "hp-acc"} data-sec={id}>
      <h2 className="hp-acc-h">
        <button
          type="button"
          className="hp-acc-hd"
          id={`${uid}-h`}
          aria-expanded={open}
          aria-controls={`${uid}-b`}
          onClick={() => {
            haptic.tap();
            onToggle(id);
          }}
        >
          <span className="ic" aria-hidden>
            {icon}
          </span>
          <span className="main">
            <span className="ttl">{title}</span>
            <span className="sub">{sub}</span>
          </span>
          <IconChevron size={18} className="chev" />
        </button>
      </h2>
      <div className="hp-acc-bd" id={`${uid}-b`} role="region" aria-labelledby={`${uid}-h`} hidden={!open}>
        {children}
      </div>
    </Panel>
  );
}

/* ── живые цифры сверху ── */

function Facts({ vars }: { vars: Vars }) {
  const tiles: { k: Key; v: string; unit: string; sub: string }[] = [
    { k: "help.tileWithdraw", v: vars.withdrawMin, unit: "TON", sub: t("help.tileWithdrawSub") },
    { k: "help.tileStake", v: vars.stake, unit: "TON", sub: t("help.tileStakeSub") },
    { k: "help.tileFee", v: vars.arenaFee, unit: "%", sub: t("help.tileFeeSub") },
    { k: "help.tileAds", v: vars.adLevel, unit: t("help.tileAdsUnit"), sub: t("help.tileAdsSub", vars) },
  ];
  return (
    <Panel level="hero" see cut="l" lift="l2" className="hp-facts-p">
      <p className="ui-label ui-shade">{t("help.factsLabel")}</p>
      <dl className="hp-facts">
        {tiles.map((x) => (
          <div key={x.k} className="hp-fact">
            <dt className="k ui-shade">{t(x.k)}</dt>
            <dd className="v">
              <Num value={x.v} unit={x.unit} size="l" className="ui-shade" />
            </dd>
            <dd className="p ui-shade">{x.sub}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

/** Профиль → «Помощь». Суммы только из GET /api/v1/help; если запрос упал или ещё идёт — ни одного числа с запасом. */
export function HelpView({
  status,
  facts,
  ambassador,
  lang,
  initialOpen = DEFAULT_OPEN,
  history = [],
  minerPreview,
  wheel,
}: {
  status: "loading" | "error" | "ready";
  facts?: HelpFacts;
  ambassador: boolean;
  lang: "ru" | "en";
  initialOpen?: HelpSection | null;
  history?: PlayerRelease[];
  minerPreview?: MinerUpgradePreviewOut;
  wheel?: WheelStatus;
}) {
  const [open, setOpen] = useState<HelpSection | null>(initialOpen);
  const toggle = (id: HelpSection) => setOpen((cur) => (cur === id ? null : id));
  const raw = status === "ready" && facts ? amounts(facts, lang) : null;
  const ok = !!raw && !!raw.fillTimeout && !!raw.priceLine && !!raw.priceBanner && !!raw.priceNeon && !!raw.priceFacade;
  const v = ok ? raw : null;
  const miner = v && minerReady(facts?.miner) ? facts!.miner : null;
  const daily = v && dailyReady(facts?.daily) ? facts!.daily : null;
  const referral = v && referralReady(facts?.referral) ? facts!.referral : null;
  const inviteOn = !!referral && Number(referral.reward_ton) > 0;
  const sec = (id: HelpSection, icon: ReactNode, title: Key, sub: Key, body: ReactNode) => (
    <Section id={id} icon={icon} title={t(title)} sub={t(sub)} open={open === id} onToggle={toggle}>
      {body}
    </Section>
  );

  return (
    <div className="space-y-5">
      <ScreenHeader eyebrow={t("nav.profile")} title={t("help.title")} action={<BackLink to="/wallet" label={t("nav.profile")} />} />

      {status === "loading" && <LoadingPanel label={t("ui.loading")} />}
      {(status === "error" || (status === "ready" && !v)) && (
        <Panel className="hp-err p-4" danger>
          <Note warn>{t("help.loadFailed")}</Note>
        </Panel>
      )}
      {v && <Facts vars={v} />}

      <div className="hp-accs">
        {sec(
          "balance",
          <IconWallet size={20} />,
          "help.balanceTitle",
          "help.balanceSub",
          <>
            <Lead>{t("help.balanceWhat")}</Lead>
            {v && facts?.deposit.enabled && (
              <div className="hp-grp">
                <Head>{t("help.depositHead")}</Head>
                <Steps items={[t("help.depositStep1")]} />
                <Note warn>{t("help.depositStep2")}</Note>
                <Kv
                  rows={[
                    [t("help.min"), <Ton v={v.depositMin} />],
                    [t("help.depositMaxK"), <Ton v={v.depositMax} />],
                    [t("help.depositNetK"), t("help.depositNetV")],
                  ]}
                />
              </div>
            )}
            {v && facts && !facts.deposit.enabled && (
              <div className="hp-grp">
                <Head>{t("help.depositHead")}</Head>
                <Note>{t("help.depositClosed")}</Note>
              </div>
            )}
            <div className="hp-grp">
              <Head>{t("help.withdrawHead")}</Head>
              <Kv
                rows={[
                  v && [t("help.min"), <Ton v={v.withdrawMin} />],
                  !!v?.withdrawMax && [t("help.withdrawMaxK"), <Ton v={v.withdrawMax} />],
                  !!v?.withdrawDaily && [t("help.withdrawDailyK"), <Ton v={v.withdrawDaily} />],
                  !!v?.withdrawPause && [
                    t("help.withdrawPauseK"),
                    <span className="hp-ton">
                      <span className="ui-num">{v.withdrawPause}</span> {t("help.hoursUnit")}
                    </span>,
                  ],
                  [t("help.withdrawFeeK"), t("help.withdrawFeeV")],
                  [t("help.withdrawReviewK"), t("help.withdrawReviewV")],
                ]}
              />
              <Steps items={[t(v && !v.linkedOnly ? "help.withdrawStep1Any" : "help.withdrawStep1"), t("help.withdrawStep2"), t("help.withdrawStep3"), t("help.withdrawStep4")]} />
            </div>
          </>,
        )}

        {sec(
          "miner",
          <IconReactor size={20} />,
          "help.minerTitle",
          "help.minerSub",
          <>
            <Lead>{t("help.minerIdea")}</Lead>
            {miner && (
              <Kv
                rows={[
                  [t("help.minerRateK"), <Rate v={miner.base_rate_ton_per_hour} />],
                ]}
              />
            )}
            {miner && (
              <div className="hp-grp">
                <Head>{t("help.minerCapsHead")}</Head>
                <Kv
                  rows={[
                    [t("stat.power"), t("help.minerLevelMaxV", { n: String(miner.caps.power) })],
                    [t("stat.capacity"), t("help.minerLevelMaxV", { n: String(miner.caps.capacity) })],
                    [t("stat.acceleration"), t("help.minerLevelMaxV", { n: String(miner.caps.acceleration) })],
                    [t("stat.luck"), t("help.minerLevelMaxV", { n: String(miner.caps.luck) })],
                    [t("stat.stability"), t("help.minerLevelMaxV", { n: String(miner.caps.stability) })],
                    [t("help.minerLevelMaxK"), t("help.minerLevelMaxV", { n: String(miner.level_max) })],
                  ]}
                />
              </div>
            )}
            {miner && (
              <div className="hp-grp">
                <Head>{t("help.minerBoostHead")}</Head>
                <Kv
                  rows={[
                    [t("help.minerBoostBaseK"), <Ton v={miner.boost_base_ton} />],
                    [t("help.minerBoostStepK"), <Ton v={miner.boost_step_ton} />],
                    [t("help.minerBoostChanceK"), t("help.minerBoostChanceV", { n: miner.boost_chance_percent })],
                  ]}
                />
                <Note>{t("help.minerBoostNote")}</Note>
              </div>
            )}
            {minerPreview && minerPreview.stats.length > 0 && (
              <div className="hp-grp">
                <MinerStatSchema stats={minerPreview.stats} />
              </div>
            )}
            <div className="hp-grp">
              <Head>{t("help.minerTokensHead")}</Head>
              <p className="ui-sec !text-[13px] !leading-[18px]">{t("help.minerFocus")}</p>
              <p className="ui-sec mt-1 !text-[13px] !leading-[18px]">{t("help.minerBlock")}</p>
              <p className="ui-sec mt-1 !text-[13px] !leading-[18px]">
                {wheel?.success_boost_bp && wheel.success_boost_cap_bp
                  ? t("help.minerBoostTokCap", { step: wheel.success_boost_bp / 100, cap: wheel.success_boost_cap_bp / 100 })
                  : t("help.minerBoostTok")}
              </p>
              <Note>{t("help.minerTokensWhere")}</Note>
              {(() => {
                const focus = wheel?.sectors?.find((s) => s.id === "focus_1");
                const block = wheel?.sectors?.find((s) => s.id === "block_1");
                const boost = wheel?.sectors?.find((s) => s.id === "success_plus_5");
                if (!focus || !block || !boost) return null;
                return (
                  <Note>
                    {t("help.minerWheelOdds", {
                      focusPct: String(focus.chance_pct),
                      blockPct: String(block.chance_pct),
                      boostPct: String(boost.chance_pct),
                    })}
                  </Note>
                );
              })()}
            </div>
            {daily && (
              <div className="hp-grp">
                <Head>{t("help.dailyHead")}</Head>
                <Kv
                  rows={[
                    ...daily.days.map((ton, i) => [t("help.dailyDayK", { n: String(i + 1) }), <Ton v={ton} />] as [string, ReactNode]),
                    [t("help.dailyWeekK"), <Ton v={daily.week_total_ton} />],
                  ]}
                />
                <Note>{t("help.dailyNote")}</Note>
              </div>
            )}
          </>,
        )}

        {sec(
          "arena",
          <IconGamepad size={20} />,
          "help.arenaTitle",
          "help.arenaSub",
          <>
            <Lead>{t("help.arenaIdea")}</Lead>
            {v && (
              <Kv
                rows={[
                  [t("help.arenaStakeK"), <Ton v={v.stake} />],
                  [t("help.arenaFeeK"), t("help.arenaFeeV", v)],
                  [t("help.arenaPrizesK"), t("help.arenaPrizesV")],
                ]}
              />
            )}
            <Steps items={[t("help.arenaStep1"), t("help.arenaStep2"), v && t("help.arenaStep3", v)]} />
            <Note>{t("help.arenaRules")}</Note>
          </>,
        )}

        {sec(
          "tasks",
          <IconTasks size={20} />,
          "help.tasksTitle",
          "help.tasksSub",
          <>
            <Lead>{t("help.tasksIdea")}</Lead>
            <div className="hp-kinds">
              <Kind name={t("help.visitName")} tag={t("help.tagSubmit")}>
                <p className="hp-tx">{t("help.visitText")}</p>
                {v && (
                  <Kv
                    rows={[
                      [t("help.visitRewardK"), <Ton v={v.visitReward} />],
                      [t("help.visitFeeK"), t("help.visitFeeV", v)],
                    ]}
                  />
                )}
              </Kind>
              <Kind name={t("help.campaignName")} tag={t("help.tagSubmit")}>
                <p className="hp-tx">{t("help.campaignText")}</p>
              </Kind>
              <Kind name={t("help.partnerName")} tag={t("help.tagBuy")} buy>
                <p className="hp-tx">{t("help.partnerText")}</p>
              </Kind>
            </div>
            <div className="hp-grp">
              <Head>{t("help.submitHead")}</Head>
              <Steps items={[t("help.submitStep1"), t("help.submitStep2"), t("help.submitStep3"), t("help.submitStep4")]} />
            </div>
            <div className="hp-grp">
              <Head>{t("help.imageHead")}</Head>
              <Kv
                rows={[
                  [t("help.imageTypeK"), t("help.imageTypeV")],
                  [t("help.imageSizeK"), t("help.imageSizeV")],
                  [t("help.imageKeepK"), t("help.imageKeepV")],
                  [t("help.imageSeeK"), t("help.imageSeeV")],
                ]}
              />
            </div>
            <div className="hp-grp">
              <Head>{t("help.createHead")}</Head>
              <Steps items={[t("help.createStep1"), t("help.createStep2")]} />
            </div>
            <Note>{t("help.tasksReport")}</Note>
            {SHOW_FAIR_PLAY && (
              <div className="hp-grp">
                <Head>{t("help.fairTitle")}</Head>
                <p className="hp-tx">{t("help.fairText")}</p>
              </div>
            )}
          </>,
        )}

        {ambassador &&
          sec(
            "amb",
            <IconKey size={20} />,
            "help.ambTitle",
            "help.ambSub",
            <Dots items={[t("help.ambWhere"), t("help.ambCreate"), t("help.ambReview"), t("help.ambLimits")]} />,
          )}

        {sec(
          "ads",
          <IconSpark size={20} />,
          "help.adsTitle",
          "help.adsSub",
          <>
            {v && (
              <Kv
                rows={[
                  [t("help.adsLevelK"), t("help.adsLevelV", v)],
                  [t("help.adsDaysK"), t("help.adsDaysV", v)],
                ]}
              />
            )}
            <Steps items={[t("help.adsStep1"), t("help.adsStep2"), t("help.adsStep3"), t("help.adsStep4")]} />
            {v && (
              <div className="hp-grp">
                <Head>{t("help.pricesHead")}</Head>
                <Kv
                  rows={[
                    [t("help.priceLineK"), <Ton v={v.priceLine} />],
                    [t("help.priceBannerK"), <Ton v={v.priceBanner} />],
                    [t("help.priceNeonK"), <Ton v={v.priceNeon} />],
                    [t("help.priceFacadeK"), <Ton v={v.priceFacade} />],
                  ]}
                />
                <p className="hp-tx sm">{t("help.pricesOwn")}</p>
              </div>
            )}
            <Note>{t("help.adsArena")}</Note>
          </>,
        )}

        {sec(
          "level",
          <IconLevel size={20} />,
          "help.levelTitle",
          "help.levelSub",
          <>
            <Lead>{t("help.levelGrows")}</Lead>
            <div className="hp-grp">
              <Head>{t("help.xpHead")}</Head>
              <ul className="hp-chips">
                {t("help.xpFrom")
                  .split(" · ")
                  .map((s) => (
                    <li key={s} className="hp-chip">
                      {s}
                    </li>
                  ))}
              </ul>
            </div>
            <Dots items={[t("help.levelOpens"), t("help.levelFee")]} />
            <Note>{t("help.levelAchievements")}</Note>
          </>,
        )}

        {sec(
          "invite",
          <IconGift size={20} />,
          "help.inviteTitle",
          "help.inviteSub",
          <>
            <Lead>{t("help.inviteLead")}</Lead>
            {referral && inviteOn && (
              <Kv
                rows={[
                  [t("help.inviteRewardK"), <Ton v={referral.reward_ton} />],
                  [t("help.inviteLevelK"), t("help.minerLevelMaxV", { n: String(referral.target_level) })],
                ]}
              />
            )}
            {referral && !inviteOn && <Note>{t("help.inviteOff")}</Note>}
            {referral && inviteOn && <Note>{t("help.inviteNote")}</Note>}
          </>,
        )}

        {sec(
          "device",
          <IconRefresh size={20} />,
          "help.deviceTitle",
          "help.deviceSub",
          <>
            <Lead>{t("help.deviceWhere")}</Lead>
            <Steps items={[t("help.deviceStep1"), t("help.deviceStep2")]} />
            <div className="hp-grp">
              <Head>{t("help.deviceArenaHead")}</Head>
              <Dots items={[t("help.deviceArena1"), t("help.deviceArena2"), t("help.deviceArena3")]} />
            </div>
          </>,
        )}
      </div>

      <Section
        id={"history" as HelpSection}
        icon={<IconSpark size={20} />}
        title={t("releases.historyTitle")}
        sub={t("releases.historySub")}
        open={open === ("history" as HelpSection)}
        onToggle={toggle}
      >
        {history.length === 0 ? (
          <p className="hp-tx">{t("releases.historyEmpty")}</p>
        ) : (
          <div className="hp-rel">
            {history.map((r) => (
              <div key={r.number} className="hp-rel-item">
                <p className="hp-rel-h">{t("releases.item", { n: String(r.number), date: r.date })}</p>
                <ul className="hp-dots">
                  {r.items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </Section>

      <List>
        <ListRow icon={<IconSupport size={20} />} title={t("help.supportTitle")} sub={t("help.supportSub")} to="/support" />
      </List>
    </div>
  );
}

export function Help() {
  useScreenBack("/wallet");
  const { data: me } = useMe();
  const facts = useHelpFacts();
  const history = useReleaseHistory();
  const preview = useMinerUpgradePreview({ enabled: true });
  const wheel = useWheelStatus();
  const lang = useLangStore((s) => s.lang);
  const status = facts.isError ? "error" : facts.data ? "ready" : "loading";
  return (
    <HelpView
      status={status}
      facts={facts.data}
      ambassador={isAmbassadorRole(me)}
      lang={lang}
      history={history.data?.items ?? []}
      minerPreview={preview.data}
      wheel={wheel.data}
    />
  );
}
