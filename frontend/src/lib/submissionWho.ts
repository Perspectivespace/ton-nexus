/** Подпись исполнителя на карточке сдачи: @username или имя, рядом внутренний #id. */

export function submissionWho(item: {
  user_id: number;
  username?: string | null;
  first_name?: string | null;
}): { name: string; idLabel: string } {
  const username = item.username?.trim();
  const first = item.first_name?.trim();
  const name = username ? `@${username}` : first || `#${item.user_id}`;
  return { name, idLabel: `#${item.user_id}` };
}
