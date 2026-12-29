import { Link } from "react-router-dom";
import { useMyTasks } from "@/api/hooks";
import { EmptyPanel, ErrorPanel, LoadingPanel, Panel, ScreenHeader, StatusPill } from "@/components/ui";
import { BackLink } from "@/components/BackLink";
import { haptic } from "@/lib/haptics";
import { useScreenBack } from "@/lib/backButton";
import { taskStatusLabel, taskStatusTone } from "@/lib/taskStatus";
import { t } from "@/i18n";

/** Авторский список: все статусы, черновики сверху (порядок задаёт GET /tasks/mine). */
export function MyTasks() {
  useScreenBack("/wallet");
  const { data, isLoading, error } = useMyTasks();

  return (
    <div className="space-y-5 min-w-0 max-w-full">
      <ScreenHeader
        eyebrow={t("nav.profile")}
        title={t("myTasks.title")}
        action={<BackLink to="/wallet" label={t("nav.profile")} />}
      />

      {isLoading && <LoadingPanel label={t("myTasks.loading")} />}
      {error && <ErrorPanel message={t("myTasks.loadFailed")} />}

      {!isLoading && !error && (data?.length ?? 0) === 0 && (
        <EmptyPanel title={t("myTasks.empty")} body={t("myTasks.emptySub")} />
      )}

      {!isLoading && !error && !!data?.length && (
        <ul className="space-y-3">
          {data.map((task) => (
            <li key={task.id}>
              <Link
                to={`/tasks/${task.id}`}
                className="block min-h-[44px] no-underline text-inherit"
                onClick={() => haptic.tap()}
              >
                <Panel className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <h2 className="ui-h min-w-0 break-words !text-[15px] !leading-[20px] !font-medium">{task.title}</h2>
                    <StatusPill tone={taskStatusTone(task.status)}>{taskStatusLabel(task.status)}</StatusPill>
                  </div>
                  <p className="ui-sec mt-2 line-clamp-2">{task.description}</p>
                  <p className="ui-num mt-3 !text-[13px] text-[var(--text-dim)]">
                    {Number(task.reward).toFixed(4)} TON
                    {" · "}
                    {task.filled_slots}/{task.total_slots}
                  </p>
                </Panel>
              </Link>
            </li>
          ))}
        </ul>
      )}

      <Link to="/tasks/new" className="ui-btn secondary block" onClick={() => haptic.tap()}>
        {t("myTasks.create")}
      </Link>
    </div>
  );
}
