import { useSupportStats } from "@/api/support";
import { Button, ErrorPanel, LoadingPanel, SectionLabel, StatTile } from "@/components/ui";

/**
 * «Саппорт» в кабинете владельца — только числа (решение 17.11): сами обращения живут в закрытом
 * Telegram-чате поддержки. Главное число — открытые: их ещё никто не ответил. Кабинет — на русском.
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
            <StatTile label="открыто" value={data.open_count} sub="ждут ответа" state={data.open_count > 0 ? "focus" : undefined} />
            <StatTile label="отвечено" value={data.answered_count} sub="ждут закрытия" />
            <StatTile label="закрыто" value={data.closed_count} sub={`всего ${data.total_count}`} />
          </div>
          <p className="ui-sec ui-onbg !text-[12px] !leading-[16px]">Сами обращения — в закрытом чате поддержки: там отвечают и закрывают.</p>
        </>
      )}
    </div>
  );
}
