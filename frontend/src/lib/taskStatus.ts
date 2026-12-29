import { t } from "@/i18n";

const STATUS_KEY: Record<string, "taskStatus.active" | "taskStatus.draft" | "taskStatus.pending" | "taskStatus.paused" | "taskStatus.rejected" | "taskStatus.finished" | "taskStatus.closed" | "taskStatus.cancelled"> = {
  active: "taskStatus.active",
  draft: "taskStatus.draft",
  pending_approval: "taskStatus.pending",
  paused: "taskStatus.paused",
  rejected: "taskStatus.rejected",
  completed: "taskStatus.finished",
  closed: "taskStatus.closed",
  cancelled: "taskStatus.cancelled",
};

/** Подпись статуса задания на языке игрока. Неизвестный статус — как пришёл с сервера. */
export function taskStatusLabel(status: string): string {
  const key = STATUS_KEY[status];
  return key ? t(key) : status;
}

export function taskStatusTone(status: string): "live" | "warn" | "danger" | "ok" | "neutral" {
  if (status === "active") return "live";
  if (status === "draft" || status === "pending_approval" || status === "paused") return "warn";
  if (status === "rejected" || status === "cancelled") return "danger";
  if (status === "completed") return "ok";
  return "neutral";
}

/** После создания всегда карточка: черновик и одобрение больше не уходят в пустой Inbox. */
export function pathAfterCreate(taskId: number): string {
  return `/tasks/${taskId}`;
}
