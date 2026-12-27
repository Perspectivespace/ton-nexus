import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiForm, ApiError } from "./client";

/* ── Тикеты поддержки: типы и запросы (backend/app/api/support.py, admin.py → /admin/support/stats) ── */

export const TICKET_CATEGORIES = ["bug", "payment", "idea", "other"] as const;
export type TicketCategory = (typeof TICKET_CATEGORIES)[number];
export type TicketStatus = "open" | "answered" | "closed";

/** Ограничения — те же, что проверяет сервер (services/support_tickets.py) */
export const TICKET_MIN = 5;
export const TICKET_MAX = 2000;
export const SHOT_MAX_BYTES = 5 * 1024 * 1024;
export const SHOT_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;

export type TicketItem = {
  id: number;
  category: TicketCategory | string;
  message: string;
  has_screenshot: boolean;
  status: TicketStatus | string;
  reply_text: string | null;
  replied_at: string | null;
  created_at: string;
};

export type TicketCreated = {
  id: number;
  category: string;
  status: string;
  has_screenshot: boolean;
  created_at: string;
};

export type SupportStats = {
  open_count: number;
  answered_count: number;
  closed_count: number;
  total_count: number;
};

/** Последние 20 обращений игрока, новые сверху */
export function useSupportTickets() {
  return useQuery({
    queryKey: ["support", "tickets"],
    queryFn: () => api<{ items: TicketItem[] }>("/api/v1/support/tickets").then((r) => r.items),
  });
}

export type TicketInput = { category: TicketCategory; message: string; screenshot?: File | null };

export function useCreateTicket() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ category, message, screenshot }: TicketInput) => {
      const form = new FormData();
      form.append("category", category);
      form.append("message", message.trim());
      if (screenshot) form.append("screenshot", screenshot, screenshot.name || "screenshot");
      return apiForm<TicketCreated>("/api/v1/support/tickets", form);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["support", "tickets"] }),
  });
}

/** Кабинет владельца, раздел «Саппорт»: только числа */
export function useSupportStats() {
  return useQuery({
    queryKey: ["owner", "support-stats"],
    queryFn: () => api<SupportStats>("/api/v1/admin/support/stats"),
  });
}

export const OWNER_TICKET_FILTERS = ["open", "answered", "closed", "all"] as const;
export type OwnerTicketFilter = (typeof OWNER_TICKET_FILTERS)[number];
export const OWNER_TICKET_LIMIT = 50;
export const TICKET_REPLY_MAX = 4000;

export type OwnerTicketAuthor = {
  id: number | null;
  username: string | null;
  display_name: string | null;
};

export type OwnerTicketItem = {
  id: number;
  status: TicketStatus | string;
  category: TicketCategory | string;
  message: string;
  reply_text: string | null;
  has_screenshot: boolean;
  created_at: string;
  replied_at: string | null;
  updated_at: string;
  author: OwnerTicketAuthor;
};

export type OwnerTicketList = {
  items: OwnerTicketItem[];
  total: number;
  limit: number;
  status: string;
  open_count: number;
  answered_count: number;
  closed_count: number;
  total_count: number;
};

export type OwnerTicketReplyOut = {
  ticket: OwnerTicketItem;
  delivered: boolean;
};

/** Очередь тикетов владельца */
export function useOwnerTickets(status: OwnerTicketFilter, enabled = true, limit = OWNER_TICKET_LIMIT) {
  return useQuery({
    queryKey: ["owner", "support-tickets", status, limit],
    enabled,
    queryFn: () => api<OwnerTicketList>(`/api/v1/admin/support/tickets?status=${status}&limit=${limit}`),
  });
}

export function useOwnerTicketReply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, text, expectedStatus }: { id: number; text: string; expectedStatus: string }) =>
      api<OwnerTicketReplyOut>(`/api/v1/admin/support/tickets/${id}/reply`, {
        method: "POST",
        body: JSON.stringify({ text: text.trim(), expected_status: expectedStatus }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["owner", "support-tickets"] });
      qc.invalidateQueries({ queryKey: ["owner", "support-stats"] });
    },
  });
}

export function useOwnerTicketClose() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api<OwnerTicketItem>(`/api/v1/admin/support/tickets/${id}/close`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["owner", "support-tickets"] });
      qc.invalidateQueries({ queryKey: ["owner", "support-stats"] });
    },
  });
}

/** 409: тикет уже разобрали в чате или в приложении — в detail.ticket актуальное состояние */
export function parseOwnerTicketConflict(e: unknown): { code: string; message: string; ticket: OwnerTicketItem | null } | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  try {
    const d = JSON.parse(e.message) as { code?: string; message?: string; ticket?: OwnerTicketItem };
    if (d && typeof d === "object") {
      return { code: String(d.code ?? "status_conflict"), message: String(d.message ?? ""), ticket: d.ticket ?? null };
    }
  } catch {
    /* detail — обычная строка */
  }
  return { code: "status_conflict", message: e.message, ticket: null };
}

/** Ошибка API тикетов: detail = {code, message} или строка */
export type TicketErr = { status: number; code: string; message: string };

export function parseTicketError(e: unknown): TicketErr {
  if (e instanceof ApiError) {
    try {
      const d = JSON.parse(e.message);
      if (d && typeof d === "object" && typeof d.code === "string") return { status: e.status, code: d.code, message: String(d.message ?? "") };
    } catch {
      /* detail — обычная строка */
    }
    return { status: e.status, code: "http_" + e.status, message: e.message };
  }
  return { status: 0, code: "network", message: e instanceof Error ? e.message : "" };
}

/** Проверка скриншота до отправки: тип и размер (код ошибки или null) */
export function checkScreenshot(f: Pick<File, "type" | "size">): "bad_type" | "too_large" | "empty_file" | null {
  const type = (f.type || "").toLowerCase().replace("image/jpg", "image/jpeg");
  if (!(SHOT_TYPES as readonly string[]).includes(type)) return "bad_type";
  if (f.size <= 0) return "empty_file";
  if (f.size > SHOT_MAX_BYTES) return "too_large";
  return null;
}
