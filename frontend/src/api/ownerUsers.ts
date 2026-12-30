import { api } from "./client";

export type OwnerUserRow = {
  id: number;
  username: string | null;
  first_name: string | null;
  last_name: string | null;
  created_at: string | null;
  balance: string;
  income_total: string;
  withdrawn_total: string;
  open_withdraw_amount: string | null;
  invitee_count: number;
  warn_signal_count: number;
};

export type OwnerUserList = {
  items: OwnerUserRow[];
  total: number;
  offset: number;
  limit: number;
};

export type OwnerUserListQuery = {
  q?: string;
  sort?: string;
  order?: string;
  has_open_withdraw?: boolean;
  has_signals?: boolean;
  offset?: number;
  limit?: number;
};

export type OwnerIncomeGroup = {
  group: string;
  label: string;
  amount: string;
  count: number;
  first_at: string | null;
  last_at: string | null;
};

export type OwnerSignal = {
  code: string;
  severity: "info" | "warn" | string;
  text: string;
  numbers: Record<string, string | number>;
};

export type OwnerUserSummary = {
  user: {
    id: number;
    username: string | null;
    first_name: string | null;
    last_name: string | null;
    created_at: string | null;
    referred_by: { id: number; username: string | null; first_name: string | null } | null;
    balances: { balance_type: string; amount: string }[];
    has_open_withdraw: boolean;
  };
  reconciliation: {
    balance_type: string;
    current: string;
    ledger_sum: string;
    difference: string;
    mismatch: boolean;
    by_type: { balance_type: string; credits: string; debits: string; net: string; count: number }[];
  };
  income: {
    groups: OwnerIncomeGroup[];
    expenses: { amount: string; count: number; first_at: string | null; last_at: string | null };
    withdrawals: { amount: string; count: number; first_at: string | null; last_at: string | null };
  };
  signals: OwnerSignal[];
  integrity: { score: number; tier: string; shadow_mode: boolean };
};

export type OwnerHistorySource = {
  reference_type: string | null;
  reference_id: number | null;
  label: string;
  path: string | null;
  withdraw_id?: number;
  withdraw_status?: string;
};

export type OwnerHistoryItem = {
  id: number;
  created_at: string | null;
  operation_type: string;
  direction: string;
  balance_type: string;
  group: string;
  group_label: string;
  amount: string;
  balance_after: string;
  description: string | null;
  source: OwnerHistorySource;
};

export type OwnerHistoryPage = {
  user_id: number;
  items: OwnerHistoryItem[];
  next_cursor: number | null;
};

export type OwnerHistoryQuery = {
  group?: string | null;
  type?: string | null;
  direction?: string | null;
  from?: string | null;
  to?: string | null;
  cursor?: number | null;
  limit?: number;
};

function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

export function fetchOwnerUsers(query: OwnerUserListQuery = {}) {
  return api<OwnerUserList>(`/api/v1/owner/users${qs(query)}`);
}

export function fetchOwnerUserSummary(userId: number) {
  return api<OwnerUserSummary>(`/api/v1/owner/users/${userId}/summary`);
}

export function fetchOwnerUserHistory(userId: number, query: OwnerHistoryQuery = {}) {
  return api<OwnerHistoryPage>(`/api/v1/owner/users/${userId}/history${qs(query)}`);
}

export function ownerDisplayName(u: { username?: string | null; first_name?: string | null; last_name?: string | null; id?: number }): string {
  if (u.username) return `@${u.username}`;
  const name = [u.first_name, u.last_name].filter(Boolean).join(" ");
  if (name) return name;
  return u.id != null ? `#${u.id}` : "Игрок";
}
