import { lazy, Suspense, useState, type ReactNode } from "react";
import { AnimatePresence } from "framer-motion";
import { useMe, usePayoutConfig, usePendingWithdrawals } from "@/api/hooks";
import { ScreenHeader, StatusPill, LoadingPanel, ErrorPanel, EmptyPanel, Tabs } from "@/components/ui";
import { WithdrawCard } from "@/components/WithdrawCard";
import { useScreenBack } from "@/lib/backButton";
import { reviewCount } from "@/lib/kassaReview";
import { BackLink } from "@/components/BackLink";
import { TowerPrizesAdmin } from "@/components/TowerPrizesAdmin";
import { DepositsAdmin } from "@/components/DepositsAdmin";

// Сессия кошелька выплат — своя копия TON Connect, отдельным чанком: Касса открывается без неё
const PayoutSession = lazy(() => import("@/components/PayoutSession"));

export function WithdrawQueue() {
  useScreenBack("/");
  const { data: me, isLoading: meLoading } = useMe();
  const q = usePendingWithdrawals();
  const [tab, setTab] = useState<"withdraw" | "deposits">("withdraw");
  const [onlyLarge, setOnlyLarge] = useState(false);

  const allowed = me?.is_owner || me?.is_admin;
  const cfg = usePayoutConfig(!!allowed);

  if (meLoading || q.isLoading) {
    return <LoadingPanel label="Загрузка очереди выводов…" />;
  }

  if (!allowed) {
    return (
      <div className="space-y-4">
        <ScreenHeader eyebrow="Управление" title="Касса" />
        <ErrorPanel message="Очередь доступна только владельцу и админам." />
        <BackLink />
      </div>
    );
  }

  if (q.isError) {
    return <ErrorPanel message="Не удалось загрузить заявки на вывод" />;
  }

  const list = q.data || [];
  const large = reviewCount(list);
  // фильтр «Крупные» есть, только пока в очереди есть помеченные; порядок всегда по времени заявки
  const shown = onlyLarge && large > 0 ? list.filter((x) => x.needs_review) : list;
  const payoutReady = !!cfg.data?.enabled && !!cfg.data.payout_wallet_raw;
  const withSession = (children: ReactNode) =>
    payoutReady && cfg.data ? (
      <Suspense fallback={<p className="ui-sec">Загрузка…</p>}>
        <PayoutSession config={cfg.data}>{children}</PayoutSession>
      </Suspense>
    ) : (
      children
    );

  return (
    <div className="space-y-5">
      <ScreenHeader
        eyebrow="Управление"
        title="Касса"
        action={
          <StatusPill tone={list.length ? "warn" : "ok"}>
            {list.length} в холде
          </StatusPill>
        }
      />

      <Tabs
        label="Раздел кассы"
        items={[
          { value: "withdraw", label: "Вывод" },
          { value: "deposits", label: "Пополнения" },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "deposits" ? (
        <DepositsAdmin isOwner={!!me?.is_owner} />
      ) : (
        <>
          <div className="ui-cut hero p-4">
            <p className="text-[13px] leading-relaxed text-[var(--text-dim)]">
              TON уже списаны с баланса и лежат в холде. «Выплатить» — перевод с
              кошелька выплат через TON Connect; заявка закроется сама, когда
              сервер найдёт его в сети. «Отклонить» — TON вернутся пользователю.
            </p>
          </div>

          {list.length === 0 && (
            <EmptyPanel
              title="Очередь пуста"
              body="Нет заявок, ждущих решения. Новые появятся здесь."
            />
          )}

          {large > 0 && (
            <Tabs
              label="Какие заявки показать"
              items={[
                { value: "all", label: `Все · ${list.length}` },
                { value: "large", label: `Крупные · ${large}` },
              ]}
              value={onlyLarge ? "large" : "all"}
              onChange={(v) => setOnlyLarge(v === "large")}
            />
          )}

          {shown.length > 0 && (
            withSession(
              <AnimatePresence mode="popLayout">
                {shown.map((item) => (
                  <WithdrawCard
                    key={item.id}
                    item={item}
                    config={cfg.data}
                    isOwner={!!me?.is_owner}
                    onDone={() => q.refetch()}
                  />
                ))}
              </AnimatePresence>
            )
          )}

          {/* призы «Башни» — решает и платит только владелец */}
          {me?.is_owner ? <TowerPrizesAdmin /> : null}
        </>
      )}

      <BackLink />
    </div>
  );
}
