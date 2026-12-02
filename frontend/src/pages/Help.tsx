import type { ReactNode } from "react";
import { useHelpFacts, useMe, type HelpFacts } from "@/api/hooks";
import { LoadingPanel, Panel, ScreenHeader, SectionLabel } from "@/components/ui";
import { t } from "@/i18n";
import { fillTimeout } from "@/lib/helpDuration";
import { useLangStore } from "@/i18n/core";
import { useScreenBack } from "@/lib/backButton";

/**
 * «Честное выполнение» выключено. Блок включается вместе со штрафом и «Честностью»:
 * пока игрок их не видит, текст не показываем.
 */
export const SHOW_FAIR_PLAY = false;

/** Роль «амбассадор» в интерфейсе — не админ и не владелец: у тех другие права, и этот текст им врёт. */
export function isAmbassadorRole(me: { is_ambassador?: boolean; is_admin?: boolean; is_owner?: boolean } | null | undefined) {
  return !!me?.is_ambassador && !me.is_admin && !me.is_owner;
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <SectionLabel>{title}</SectionLabel>
      <Panel className="space-y-3 p-4">{children}</Panel>
    </section>
  );
}

function P({ children }: { children: ReactNode }) {
  return <p className="ui-sec">{children}</p>;
}

function amounts(facts: HelpFacts, lang: "ru" | "en") {
  const price = facts.ads.price_per_day;
  return {
    depositMin: facts.deposit.min_ton,
    depositMax: facts.deposit.max_ton,
    withdrawMin: facts.withdraw.min_ton,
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

/** Профиль → «Помощь». Суммы только из GET /api/v1/help; если запрос упал — ни одного числа с запасом. */
export function HelpView({
  status,
  facts,
  ambassador,
  lang,
}: {
  status: "loading" | "error" | "ready";
  facts?: HelpFacts;
  ambassador: boolean;
  lang: "ru" | "en";
}) {
  const vars = status === "ready" && facts ? amounts(facts, lang) : null;
  const numbersOk = !!vars && !!vars.fillTimeout && !!vars.priceLine && !!vars.priceBanner && !!vars.priceNeon && !!vars.priceFacade;

  return (
    <div className="space-y-5">
      <ScreenHeader title={t("help.title")} />
      <p className="ui-sec">{t("help.sub")}</p>
      {status === "loading" && <LoadingPanel label={t("ui.loading")} />}
      {status === "error" && <p className="ui-sec">{t("help.loadFailed")}</p>}

      <Block title={t("help.balanceTitle")}>
        <P>{t("help.balanceWhat")}</P>
        {numbersOk && facts?.deposit.enabled && <P>{t("help.depositHow", vars)}</P>}
        {numbersOk && facts && !facts.deposit.enabled && <P>{t("help.depositClosed")}</P>}
        {numbersOk && <P>{t("help.withdrawHow", vars)}</P>}
      </Block>

      <Block title={t("help.arenaTitle")}>
        <P>{t("help.arenaIdea")}</P>
        {numbersOk && <P>{t("help.arenaMoney", vars)}</P>}
        <P>{t("help.arenaRules")}</P>
      </Block>

      <Block title={t("help.tasksTitle")}>
        <P>{t("help.tasksIdea")}</P>
        {numbersOk && <P>{t("help.tasksVisit", vars)}</P>}
        <P>{t("help.tasksCampaign")}</P>
        <P>{t("help.tasksPartner")}</P>
        <P>{t("help.tasksSubmit")}</P>
        <P>{t("help.tasksReview")}</P>
        <P>{t("help.tasksCreate")}</P>
        {SHOW_FAIR_PLAY && (
          <>
            <P>{t("help.fairTitle")}</P>
            <P>{t("help.fairText")}</P>
          </>
        )}
      </Block>

      {ambassador && (
        <Block title={t("help.ambTitle")}>
          <P>{t("help.ambWhere")}</P>
          <P>{t("help.ambCreate")}</P>
          <P>{t("help.ambReview")}</P>
          <P>{t("help.ambLimits")}</P>
        </Block>
      )}

      <Block title={t("help.adsTitle")}>
        {numbersOk && <P>{t("help.adsBuy", vars)}</P>}
        {numbersOk && <P>{t("help.adsPrices", vars)}</P>}
        <P>{t("help.adsArena")}</P>
      </Block>

      <Block title={t("help.levelTitle")}>
        <P>{t("help.levelHow")}</P>
        <P>{t("help.levelAchievements")}</P>
      </Block>

      <Block title={t("help.deviceTitle")}>
        <P>{t("help.deviceWhere")}</P>
        <P>{t("help.deviceStuck")}</P>
        <P>{t("help.deviceArena")}</P>
      </Block>
    </div>
  );
}

export function Help() {
  useScreenBack("/wallet");
  const { data: me } = useMe();
  const facts = useHelpFacts();
  const lang = useLangStore((s) => s.lang);
  const status = facts.isError ? "error" : facts.data ? "ready" : "loading";
  return <HelpView status={status} facts={facts.data} ambassador={isAmbassadorRole(me)} lang={lang} />;
}
