import { useMe } from "@/api/hooks";
import { ErrorPanel, LoadingPanel, StatusPill } from "@/components/ui";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { DeployPanel } from "@/components/DeployPanel";
import { CityPauseToggle } from "@/components/owner/CityPauseToggle";
import { CityResetPanel } from "@/components/owner/CityResetPanel";
import { LaunchChecklistCompact } from "@/components/owner/LaunchChecklist";

/** Деплой — отдельный экран рабочей зоны, только для деплойеров (права проверяет сервер). */
export function Deploy() {
  const { data: me, isLoading } = useMe();
  if (isLoading) return <LoadingPanel label="Проверка доступа…" />;
  if (!me?.can_deploy) {
    return (
      <OwnerShell eyebrow="Управление" title="Нет доступа">
        <ErrorPanel message="Деплой доступен только деплойерам." />
      </OwnerShell>
    );
  }
  return (
    <OwnerShell eyebrow="Управление" title="Деплой" status={<StatusPill tone="ok">в сети</StatusPill>}>
      <CityPauseToggle />
      <LaunchChecklistCompact canOpenOwner={!!me.is_owner} />
      <CityResetPanel />
      <DeployPanel />
    </OwnerShell>
  );
}

