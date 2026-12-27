import { Link } from "react-router-dom";
import { useSupportStats } from "@/api/support";
import { Button, ErrorPanel, LoadingPanel, SectionLabel, StatTile } from "@/components/ui";

/**
 * «Саппорт» в кабинете владельца: числа и переход во вкладку «Тикеты».
 * Отвечать можно в приложении или в закрытом чате — статусы синхронны. Кабинет — на русском.
 */
export function SupportOwner() {
  const { data, isLoading, error, refetch, isFetching } = useSupportStats();
  return (
    <div className="space-y-2">
      <SectionLabel
        action={
          <Button kind="secondary" className="night" size="sm" onClick={() => refetch()} disabled={isFetching}>
            {isFetching ? "обновляю…" : "обновить"}
          </Button>
        }
      >
        Саппорт
      </SectionLabel>
      {isLoading && <LoadingPanel label="Загрузка обращений…" />}
      {error && <ErrorPanel message="Не удалось загрузить счётчик обращений" />}
      {data && (
        <>
          <div className="grid grid-cols-3 gap-2">
            <Link to="/inbox?tab=tickets&status=open" className="ow-support-tile">
              <StatTile label="открыто" value={data.open_count} sub="ждут ответа" state={data.open_count > 0 ? "focus" : undefined} />
            </Link>
            <Link to="/inbox?tab=tickets&status=answered" className="ow-support-tile">
              <StatTile label="отвечено" value={data.answered_count} sub="ждут закрытия" />
            </Link>
            <Link to="/inbox?tab=tickets&status=closed" className="ow-support-tile">
              <StatTile label="закрыто" value={data.closed_count} sub={`всего ${data.total_count}`} />
            </Link>
          </div>
          <Link to="/inbox?tab=tickets" className="ui-btn secondary block">
            Открыть тикеты
          </Link>
          <p className="ui-sec ui-onbg !text-[12px] !leading-[16px]">
            Отвечать можно прямо в приложении или в закрытом чате поддержки — всё синхронно.
          </p>
        </>
      )}
    </div>
  );
}
