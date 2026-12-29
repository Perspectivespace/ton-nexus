import type { ReactNode } from "react";
import { useMe, usePendingSubmissions, usePendingTaskApprovals, usePendingWithdrawals } from "@/api/hooks";
import { useAdminReports } from "@/api/reports";
import { IconCheck, IconGear, IconOut, IconRefresh, IconRules, IconSpark, IconTasks, IconUser } from "@/components/icons";
import { List, ListRow, SectionLabel, StatusPill } from "@/components/ui";

const POLL_MS = 60_000;

/** Подпись под разделом: кто его видит (видимость та же, что и раньше — по ролям) */
export const WORK_NOTE = "Видно только команде: владельцу, админам, амбассадорам и деплоерам. Игроки этот раздел не видят.";

/** Подпись строки «Роли»: что этот человек может выдавать */
export function rolesSub(owner: boolean, deployer: boolean): string {
  if (owner && deployer) return "Админы и владельцы";
  return owner ? "Админы" : "Владельцы";
}

/** Счётчик «ждёт решения» справа в строке — только когда есть что разбирать. */
function Count({ n }: { n: number }) {
  return n > 0 ? <StatusPill tone="warn">{n}</StatusPill> : null;
}

/**
 * «Управление» — единственный вход в инструменты команды; последний раздел «Профиля» (/wallet), DESIGN.md §14.1.
 * Строки показываются по роли; доступ всё равно проверяет сервер, здесь только видимость.
 * Сначала очереди со счётчиками, потом создание, потом кабинет, роли и деплой.
 */
export function WorkArea() {
  const { data: me } = useMe();
  const moderator = !!(me?.is_owner || me?.is_admin || me?.is_ambassador);
  const staff = !!(me?.is_owner || me?.is_admin);
  // Пока открыт «Профиль», счётчики обновляются раз в минуту (вкладка в фоне — не опрашиваем).
  const subs = usePendingSubmissions(moderator, POLL_MS);
  const approvals = usePendingTaskApprovals(staff, POLL_MS);
  const withdraws = usePendingWithdrawals(staff, POLL_MS);
  const reports = useAdminReports("open", staff, 1);

  if (!me || !(moderator || me.is_owner || me.can_deploy)) return null;

  const nMod = (subs.data?.length ?? 0) + (staff ? (approvals.data?.length ?? 0) + (reports.data?.open_count ?? 0) : 0);
  const nCash = staff ? withdraws.data?.length ?? 0 : 0;
  const total = nMod + nCash;

  const rows: ReactNode[] = [];
  if (moderator) {
    rows.push(
      <ListRow
        key="inbox"
        to="/inbox"
        icon={<IconCheck size={20} />}
        title="Модерация"
        sub={staff ? "Сдачи, публикации и жалобы" : "Сдачи по вашим заданиям"}
        trailing={<Count n={nMod} />}
      />,
    );
  }
  if (staff) {
    rows.push(
      <ListRow
        key="cash"
        to="/withdraws"
        icon={<IconOut size={20} />}
        title="Касса"
        sub="Заявки на вывод TON"
        trailing={<Count n={nCash} />}
      />,
    );
  }
  if (moderator) {
    rows.push(
      <ListRow
        key="new"
        to="/tasks/new"
        icon={<IconSpark size={20} />}
        title="Новое задание"
        sub={staff ? "Сразу в ленту или черновиком" : "Уйдёт на одобрение админу"}
      />,
    );
    rows.push(
      <ListRow
        key="mine"
        to="/tasks/mine"
        icon={<IconTasks size={20} />}
        title="Мои задания"
        sub="Черновики, одобрение и опубликованные"
      />,
    );
  }
  if (me.is_owner) {
    rows.push(
      <ListRow
        key="owner"
        to="/owner"
        icon={<IconGear size={20} />}
        title="Кабинет владельца"
        sub="Обзор · промо · экономика"
      />,
    );
  }
  if (staff) {
    // гид по настройкам и механикам: владелец и админы
    rows.push(
      <ListRow
        key="guide"
        to="/owner-guide"
        icon={<IconRules size={20} />}
        title="Гид владельца"
        sub="Настройки и механики по шагам"
      />,
    );
  }
  if (me.is_owner || me.can_deploy) {
    // админов назначает владелец, владельцев — деплойер
    rows.push(
      <ListRow key="roles" to="/roles" icon={<IconUser size={20} />} title="Роли" sub={rolesSub(me.is_owner, me.can_deploy)} />,
    );
  }
  if (me.can_deploy) {
    rows.push(
      <ListRow key="deploy" to="/deploy" icon={<IconRefresh size={20} />} title="Деплой" sub="Тест и прод" />,
    );
  }

  return (
    <section className="space-y-2.5 pt-1" aria-label="Управление">
      <SectionLabel action={total > 0 ? <StatusPill tone="warn">{total} ждут</StatusPill> : undefined}>
        Управление
      </SectionLabel>
      <List>{rows}</List>
      <p className="ui-sec px-1 !text-[12px] !leading-[16px]">{WORK_NOTE}</p>
    </section>
  );
}
