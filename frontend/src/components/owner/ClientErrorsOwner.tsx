import { useState } from "react";
import {
  useClientErrorDetail,
  useClientErrors,
  useClientErrorsClear,
  type ClientErrorItem,
  type ClientErrorsScope,
} from "@/api/hooks";
import {
  Button,
  EmptyPanel,
  ErrorPanel,
  List,
  ListRow,
  LoadingPanel,
  Panel,
  SectionLabel,
  StatTile,
  StatusPill,
  Tabs,
  useToast,
} from "@/components/ui";
import { haptic } from "@/lib/haptics";

/** Ошибки приложения у игроков (P6): сгруппированы по отпечатку, без личных данных. Кабинет — на русском. */
const KIND_RU: Record<ClientErrorItem["kind"], string> = { error: "ошибка", rejection: "промис", render: "экран" };
const when = (iso: string) => new Date(iso).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

function Detail({ id }: { id: number }) {
  const { data, isLoading } = useClientErrorDetail(id);
  if (isLoading) return <p className="ui-sec px-4 pb-3">Загрузка…</p>;
  if (!data) return null;
  return (
    <div className="space-y-1 px-4 pb-3">
      <p className="ui-sys break-words">
        сборка {data.build ?? "—"} · {data.platform ?? "—"} · впервые {when(data.first_seen_at)}
      </p>
      {data.stack ? <pre className="ce-stack">{data.stack}</pre> : <p className="ui-sec">Стека нет.</p>}
    </div>
  );
}

export function ClientErrorsOwner() {
  const [scope, setScope] = useState<ClientErrorsScope>("recent");
  const { data, isLoading, error, refetch, isFetching } = useClientErrors(scope);
  const clear = useClientErrorsClear();
  const toast = useToast();
  const [open, setOpen] = useState<number | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  const archiveCount = data?.groups ?? 0;
  const tabs = [
    { value: "recent" as const, label: "За 7 дней" },
    { value: "all" as const, label: archiveCount > 0 ? `Архив · ${archiveCount}` : "Архив" },
  ];

  const emptyRecent = scope === "recent" && (data?.groups_7d ?? 0) === 0;
  const emptyArchive = scope === "all" && (data?.items.length ?? 0) === 0;

  return (
    <div className="space-y-2">
      <SectionLabel
        action={
          <Button kind="ghost" onClick={() => refetch()} disabled={isFetching}>
            {isFetching ? "обновляю…" : "обновить"}
          </Button>
        }
      >
        Ошибки приложения
      </SectionLabel>
      {isLoading && <LoadingPanel label="Загрузка ошибок…" />}
      {error && <ErrorPanel message="Не удалось загрузить ошибки" />}
      {data && (
        <>
          <div className="grid grid-cols-3 gap-2">
            <StatTile label="за 24 ч" value={data.groups_24h} sub="видов" />
            <StatTile label="за 7 дней" value={data.groups_7d} sub="видов" />
            <StatTile label="всего" value={data.events} sub="случаев" />
          </div>
          <Tabs
            kind="blocks"
            label="Период ошибок"
            items={tabs}
            value={scope}
            onChange={(v) => {
              haptic.tap();
              setOpen(null);
              setConfirmClear(false);
              setScope(v);
            }}
          />
          {emptyRecent ? (
            <EmptyPanel
              title="За последние 7 дней ошибок нет"
              body={
                archiveCount > 0
                  ? "Старые записи лежат в архиве. Список можно очистить."
                  : "Сюда попадают сбои у игроков: необработанные ошибки, отклонённые промисы и падения экрана."
              }
            />
          ) : emptyArchive ? (
            <EmptyPanel title="Ошибок нет" body="Сюда попадают сбои у игроков: необработанные ошибки, отклонённые промисы и падения экрана." />
          ) : (
            <List>
              {data.items.map((it) => (
                <div key={it.id}>
                  <ListRow
                    title={<span className="ce-msg">{it.message}</span>}
                    sub={`${KIND_RU[it.kind] ?? it.kind} · ${it.route ?? "—"} · игроков ${it.users} · ${when(it.last_seen_at)}`}
                    trailing={<StatusPill tone={it.count >= 10 ? "warn" : "neutral"}>×{it.count}</StatusPill>}
                    chevron={false}
                    onClick={() => setOpen(open === it.id ? null : it.id)}
                  />
                  {open === it.id && <Detail id={it.id} />}
                </div>
              ))}
            </List>
          )}
          {archiveCount > 0 &&
            (confirmClear ? (
              <Panel className="ce-confirm space-y-3 p-4">
                <p className="ui-h">Очистить список?</p>
                <p className="ui-sec">Записи пропадут из кабинета. Новые случаи появятся снова.</p>
                <div className="ce-confirm-actions">
                  <Button
                    kind="danger"
                    disabled={clear.isPending}
                    onClick={() => {
                      clear.mutate(undefined, {
                        onSuccess: (r) => {
                          setConfirmClear(false);
                          setOpen(null);
                          toast({ kind: "ok", title: "Список очищен", sub: r.deleted ? `Удалено: ${r.deleted}` : undefined });
                        },
                        onError: (e) => toast({ kind: "danger", title: "Не удалось очистить", sub: e instanceof Error ? e.message : undefined }),
                      });
                    }}
                  >
                    {clear.isPending ? "очищаю…" : "Да, очистить"}
                  </Button>
                  <Button kind="secondary" disabled={clear.isPending} onClick={() => setConfirmClear(false)}>
                    Отмена
                  </Button>
                </div>
              </Panel>
            ) : (
              <Button kind="ghost" disabled={clear.isPending} onClick={() => setConfirmClear(true)}>
                Очистить
              </Button>
            ))}
        </>
      )}
    </div>
  );
}
