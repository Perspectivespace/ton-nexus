import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./client";

/* ── Жалобы на задания: типы и запросы (backend/app/api/reports.py) ── */

export const REPORT_REASONS = ["spam", "scam", "mismatch", "unsafe", "prohibited", "other"] as const;
export type ReportReason = (typeof REPORT_REASONS)[number];
export const REPORT_STATUSES = ["open", "accepted", "rejected"] as const;
export type ReportStatus = (typeof REPORT_STATUSES)[number];
export const REPORT_FILTERS = ["open", "accepted", "rejected", "all"] as const;
export type ReportFilter = (typeof REPORT_FILTERS)[number];
export const REPORT_COMMENT_MAX = 500;
export const REPORT_NOTE_MAX = 500;
export const REPORT_LIST_LIMIT = 50;

export type ReportUserBrief = {
  id: number;
  telegram_id: number;
  username: string | null;
  first_name: string | null;
};

export type ReportCreated = {
  id: number;
  task_id: number;
  reason: string;
  status: string;
  created_at: string;
};

export type ReportItem = {
  id: number;
  task_id: number;
  task_title: string | null;
  task_status: string | null;
  author: ReportUserBrief | null;
  reporter: ReportUserBrief | null;
  reason: string;
  reason_label: string;
  comment: string | null;
  status: string;
  resolution_note: string | null;
  resolved_by: ReportUserBrief | null;
  resolved_at: string | null;
  created_at: string;
};

export type ReportList = {
  items: ReportItem[];
  total: number;
  open_count: number;
  limit: number;
  offset: number;
  status: string;
};

export type ReportResolveOut = {
  id: number;
  status: string;
  resolution_note: string | null;
  resolved_by_id: number | null;
  resolved_at: string | null;
};

export type ReportErr = { status: number; code: string; message: string };

const MARK_PREFIX = "tn-reported:";

export function wasReported(taskId: number): boolean {
  try {
    return sessionStorage.getItem(MARK_PREFIX + taskId) === "1";
  } catch {
    return false;
  }
}

export function markReported(taskId: number): void {
  try {
    sessionStorage.setItem(MARK_PREFIX + taskId, "1");
  } catch {
    /* нет доступа к хранилищу — пометка живёт только в состоянии экрана */
  }
}

export function parseReportError(e: unknown): ReportErr {
  if (e instanceof ApiError) {
    try {
      const d = JSON.parse(e.message);
      if (d && typeof d === "object" && typeof d.code === "string") {
        return { status: e.status, code: d.code, message: String(d.message ?? "") };
      }
    } catch {
      /* detail — обычная строка */
    }
    return { status: e.status, code: "http_" + e.status, message: e.message };
  }
  return { status: 0, code: "network", message: e instanceof Error ? e.message : "" };
}

export function useCreateReport(taskId: number) {
  return useMutation({
    mutationFn: (body: { reason: ReportReason; comment?: string | null }) =>
      api<ReportCreated>(`/api/v1/tasks/${taskId}/reports`, {
        method: "POST",
        body: JSON.stringify({ reason: body.reason, comment: body.comment?.trim() || null }),
      }),
  });
}

export function useAdminReports(status: ReportFilter, enabled = true, limit = REPORT_LIST_LIMIT) {
  return useQuery({
    queryKey: ["reports", "admin", status, limit],
    enabled,
    queryFn: () => api<ReportList>(`/api/v1/admin/reports?status=${status}&limit=${limit}`),
  });
}

export function useResolveReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      decision,
      note,
    }: {
      id: number;
      decision: "accepted" | "rejected";
      note?: string | null;
    }) =>
      api<ReportResolveOut>(`/api/v1/admin/reports/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ decision, note: note?.trim() || null }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reports"] });
    },
  });
}
