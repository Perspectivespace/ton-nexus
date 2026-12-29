/** Пояснение черновика для кабинета владельца (только RU). */

export type DraftTaskFields = {
  title: string;
  description: string;
  task_type: string;
  target_url: string | null;
  reward: string;
  total_slots: number;
  partner_user_id?: number | null;
};

const TYPE_NEEDS_URL = new Set(["visit", "link", "campaign", "partner"]);

/** Поля, без которых черновик нельзя опубликовать. Пустой список — карточка уже заполнена. */
export function draftMissingFields(task: DraftTaskFields): string[] {
  const missing: string[] = [];
  if (task.title.trim().length < 3) missing.push("название");
  if (task.description.trim().length < 3) missing.push("описание");
  if (TYPE_NEEDS_URL.has(task.task_type) && !(task.target_url ?? "").trim()) missing.push("ссылка");
  if (task.task_type !== "partner" && !(Number(task.reward) > 0)) missing.push("награда");
  if (task.task_type === "partner" && !(Number(task.reward) > 0)) missing.push("цена");
  if (!Number.isInteger(task.total_slots) || task.total_slots < 1) missing.push("число выполнений");
  if (task.task_type === "partner" && !task.partner_user_id) missing.push("партнёр");
  return missing;
}

export function draftOwnerTitle(): string {
  return "Черновик: задание ещё не в ленте";
}

/** Почему статус «черновик» и что должно произойти, чтобы задание стало активным. */
export function draftOwnerBody(task: DraftTaskFields): string {
  if (task.task_type === "partner") {
    return "Партнёрская услуга ещё не опубликована. Бюджет не списывается: после публикации она появится в ленте. Владелец не активирует черновик этой карточкой.";
  }
  return "Автор ещё не оплатил бюджет. Задание станет активным после публикации со списанием бюджета с баланса автора. Без оплаты активировать нельзя.";
}
