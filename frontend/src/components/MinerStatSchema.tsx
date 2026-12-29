import type { MinerStatKey, MinerStatPreview } from "@/api/types";
import { Panel } from "@/components/ui";
import { t } from "@/i18n";
import { schemaValue } from "@/lib/upgradePreview";

const SCHEMA: Record<MinerStatKey, () => string> = {
  power: () => t("upgrade.schemaPower"),
  capacity: () => t("upgrade.schemaCapacity"),
  acceleration: () => t("upgrade.schemaAcceleration"),
  luck: () => t("upgrade.schemaLuck"),
  stability: () => t("upgrade.schemaStability"),
};

function effectLabels() {
  return {
    tonPerHour: t("upgrade.tonPerHour"),
    tonPerCycle: t("upgrade.tonPerCycle"),
    hours: t("upgrade.hoursShort"),
    noSpread: t("upgrade.noSpread"),
    success: t("upgrade.successTail"),
  };
}

/** Схема «что на что влияет»: 5 строк с текущими цифрами игрока. */
export function MinerStatSchema({ stats }: { stats: MinerStatPreview[] }) {
  const labels = effectLabels();
  return (
    <Panel className="us-map p-4">
      <p className="ui-label">{t("upgrade.schema")}</p>
      <ul className="mt-2 space-y-2">
        {stats.map((stat) => (
          <li key={stat.key} className="us-map-row">
            <span className="ui-sec !text-[12px] !leading-[16px]">{SCHEMA[stat.key]()}</span>
            <span className="ui-num text-[var(--text)]">{schemaValue(stat, labels)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
