import type { WithdrawLimitsData } from "@/lib/withdrawLimitsHint";
import { useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, apiBlob, apiUpload } from "./client";
import { compressImageForUpload } from "@/lib/compressImage";
import { t } from "@/i18n";
import { setServerClock } from "@/lib/cityPhase";
import { isLang, setLang, useLangStore, type Lang } from "@/i18n/core";
import type {
  DeployJob,
  DeployOverview,
  DeployerOut,
  StaffOut,
  UserSearchRow,
  MeOut,
  MinerOut,
  MinerUpgradePreviewOut,
  TaskOut,
  TowerFinish,
  TowerStart,
  TowerStatus,
  TowerLeaderboard,
  TowerPrizesAdmin,
  RatingBoard,
  RatingKind,
  RatingPeriod,
  RatingSummary,
} from "./types";

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<MeOut>("/api/v1/me"),
  });
}

/** Язык с сервера (выбор в Профиле с любого устройства) главнее сохранённого на этом устройстве */
export function useLangSync() {
  const { data: me } = useMe();
  const lang = useLangStore((s) => s.lang);
  useEffect(() => {
    if (me && isLang(me.lang) && me.lang !== lang) setLang(me.lang);
    // смотрим только на ответ сервера: локальное переключение уже записано в кэш me (useSetLang)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me?.lang]);
}

/** Переключатель «Язык / Language»: сразу меняет интерфейс, на сервере — для всех устройств */
export function useSetLang() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (lang: Lang) => api<{ lang: string; lang_chosen: boolean }>("/api/v1/me/lang", { method: "PUT", body: JSON.stringify({ lang }) }),
    onMutate: (lang: Lang) => {
      const prev = useLangStore.getState().lang;
      qc.setQueryData<MeOut>(["me"], (m) => (m ? { ...m, lang, lang_chosen: true } : m));
      setLang(lang);
      return { prev };
    },
    onError: (_e, _lang, ctx) => {
      if (!ctx) return;
      qc.setQueryData<MeOut>(["me"], (m) => (m ? { ...m, lang: ctx.prev } : m));
      setLang(ctx.prev);
    },
  });
}

export function useMiner(opts?: { fresh?: boolean }) {
  return useQuery({
    queryKey: ["miner"],
    queryFn: () => api<MinerOut>("/api/v1/miner"),
    // fresh — перезапросить при открытии экрана (цена попытки могла измениться в настройках экономики)
    ...(opts?.fresh ? { refetchOnMount: "always" as const } : {}),
  });
}

/** Предпросмотр статов и шансов. Фокус/Запрет — те же параметры, что у попытки. */
export function useMinerUpgradePreview(opts?: {
  use_focus_on?: string | null;
  block_type?: string | null;
  enabled?: boolean;
}) {
  const focus = opts?.use_focus_on ?? null;
  const block = opts?.block_type ?? null;
  return useQuery({
    queryKey: ["miner", "upgrade-preview", focus, block],
    queryFn: () => {
      const q = new URLSearchParams();
      if (focus) q.set("use_focus_on", focus);
      if (block) q.set("block_type", block);
      const qs = q.toString();
      return api<MinerUpgradePreviewOut>(`/api/v1/miner/upgrade-preview${qs ? `?${qs}` : ""}`);
    },
    enabled: opts?.enabled ?? false,
    placeholderData: keepPreviousData,
  });
}

export function useMinerStart() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<MinerOut>("/api/v1/miner/start", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["miner"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useMinerClaim() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api<{ miner: MinerOut; claimed: string }>("/api/v1/miner/claim", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["miner"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useTasks() {
  return useQuery({
    queryKey: ["tasks"],
    queryFn: () => api<TaskOut[]>("/api/v1/tasks"),
  });
}

export function useMyTasks(limit = 100, offset = 0) {
  return useQuery({
    queryKey: ["tasks", "mine", limit, offset],
    queryFn: () => api<TaskOut[]>(`/api/v1/tasks/mine?limit=${limit}&offset=${offset}`),
  });
}

export function useDailyClaim() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<DailyClaim>("/api/v1/daily/claim", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["daily"] });
    },
  });
}

export type UpgradeOut = {
  upgrade_type: string;
  cost: string;
  success_chance_bp: number;
  success: boolean;
  new_level: number | null;
  used_focus: boolean;
  used_block_type: string | null;
  burned: boolean;
};

export function useMinerUpgrade() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body?: { use_focus_on?: string | null; block_type?: string | null }) =>
      api<UpgradeOut>("/api/v1/miner/upgrade", {
        method: "POST",
        body: JSON.stringify(body ?? {}),
      }),
    // и после ошибки: цена и уровни на сервере могли измениться
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["miner"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["miner", "upgrade-preview"] });
    },
  });
}

export type DailyStatus = {
  claimed_today: boolean;
  streak: number;
  check_date: string;
  /** когда снова можно отметиться (00:00 МСК); null — можно сейчас. Нет у старого сервера. */
  next_claim_at?: string | null;
  /** часы сервера — поправка для отсчёта */
  server_time?: string;
  /** день 7-дневного круга «сегодня» (1..7): уже полученный или тот, что даст следующая отметка */
  cycle_day?: number;
  /** награды всех 7 дней круга. Нет у старого сервера — полоса не показывается. */
  rewards?: DailyDay[];
};

export type DailyDay = { day: number; ton: string; xp: number; focus: number };

export type DailyClaim = {
  already_claimed: boolean;
  streak: number;
  cycle_day?: number;
  reward_ton: string;
  reward_xp: number;
  reward_focus: number;
  check_date: string;
  next_claim_at?: string;
};

export function useDailyStatus() {
  return useQuery({
    queryKey: ["daily"],
    queryFn: () => api<DailyStatus>("/api/v1/daily/status"),
  });
}

export type WheelSector = {
  id: string;
  label: string;
  weight: number;
  /** шанс сектора в процентах, из весов в настройках владельца */
  chance_pct: number;
};

export type WheelStatus = {
  free_spins_per_day: number;
  used_today: number;
  left_today: number;
  /** нет у старого сервера — тогда шансы не показываем */
  sectors?: WheelSector[];
  /** "default" — в настройках все веса 0 или некорректны, действуют запасные */
  weights_source?: "settings" | "default";
  /** когда появятся новые бесплатные вращения (00:00 МСК) */
  next_reset_at?: string | null;
  /** шаг сектора «+N% к успеху», bp. Нет у старого сервера */
  success_boost_bp?: number;
  /** потолок накопленного бонуса к успеху, bp. Нет у старого сервера */
  success_boost_cap_bp?: number;
};

export type SpinOut = {
  item_id: string;
  label: string;
  reward_ton: string;
  reward_xp: number;
  reward_focus: number;
  reward_block: number;
  success_boost_bp: number;
  free_spins_left_today: number;
};

export function useWheelStatus() {
  return useQuery({
    queryKey: ["wheel"],
    queryFn: () => api<WheelStatus>("/api/v1/wheel/status"),
  });
}

export function useWheelSpin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<SpinOut>("/api/v1/wheel/spin", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["wheel"] });
    },
  });
}

export type TaskDetail = {
  id: number;
  title: string;
  description: string;
  task_type: string;
  target_url: string | null;
  reward: string;
  total_slots: number;
  filled_slots: number;
  status: string;
  min_level: number;
  xp_reward: number;
  creator_id: number;
  expires_at?: string | null;
  commission_bp?: number | null;
  partner_user_id?: number | null;
  partner_name?: string | null;
  purchased?: boolean | null;
  proof_required?: boolean;
  creator_badge?: TaskOut["creator_badge"];
  my_status?: TaskOut["my_status"];
  /** черновик: сумма публикации с сервера (выплаты + комиссия); иначе нет */
  publish_cost?: string | null;
};

export type PurchaseOut = {
  purchase_id: number;
  task_id: number;
  already: boolean;
  amount: string;
  fee: string;
  partner_gets: string;
  xp: number;
  balance: string;
};

/** Покупка партнёрской услуги с баланса; повтор возвращает ту же покупку (already) */
export function useTaskBuy(taskId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<PurchaseOut>(`/api/v1/tasks/${taskId}/buy`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["task", taskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["balance"] });
    },
  });
}

export function useTaskClose(taskId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<TaskDetail>(`/api/v1/tasks/${taskId}/close`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["task", taskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export type SubmissionOut = {
  id: number;
  task_id: number;
  user_id: number;
  status: string;
  proof_text: string | null;
  proof_url: string | null;
  review_note: string | null;
  proof_image_id?: number | null;
  proof_image_state?: "available" | "deleted" | null;
  proof_delete_after?: string | null;
  username?: string | null;
  first_name?: string | null;
};

export function useTask(taskId: number | null) {
  return useQuery({
    queryKey: ["task", taskId],
    queryFn: () => api<TaskDetail>(`/api/v1/tasks/${taskId}`),
    enabled: taskId != null && taskId > 0,
  });
}

export function useTaskSubmit(taskId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { proof_text?: string | null; proof_url?: string | null; proof_upload_id?: number | null }) =>
      api<SubmissionOut>(`/api/v1/tasks/${taskId}/submit`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", taskId] });
    },
  });
}

export type ProofUploadOut = { id: number; mime: string; size: number };

/** Скриншот выполнения: сырые байты картинки → id загрузки для /submit */
export function useProofUpload(taskId: number) {
  return useMutation({
    mutationFn: async (file: Blob) => {
      const ready =
        file instanceof File
          ? await compressImageForUpload(file, { tooLargeMessage: t("ui.fileTooLarge") })
          : file;
      return apiUpload<ProofUploadOut>(`/api/v1/tasks/${taskId}/proof-upload`, ready);
    },
  });
}

/** Скриншот заявки для проверяющего: blob → object URL (освобождается при размонтировании) */
export function useProofImage(proofId: number | null | undefined) {
  const q = useQuery({
    queryKey: ["proof-image", proofId],
    queryFn: () => apiBlob(`/api/v1/tasks/proofs/${proofId}/image`),
    enabled: proofId != null,
    staleTime: Infinity,
    gcTime: 60_000,
    retry: false,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!q.data) {
      setUrl(null);
      return;
    }
    const u = URL.createObjectURL(q.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [q.data]);
  return { url, isLoading: q.isLoading, error: q.error };
}

export type EconomySetting = {
  key: string;
  value: unknown;
  description: string | null;
  group: string | null;
  label: string | null;
};

export function useEconomySettings(enabled = true) {
  return useQuery({
    queryKey: ["economy"],
    queryFn: () => api<EconomySetting[]>("/api/v1/economy/settings"),
    enabled,
  });
}

export function useEconomyUpdate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, value }: { key: string; value: unknown }) =>
      api<EconomySetting>(`/api/v1/economy/settings/${key}`, {
        method: "PUT",
        body: JSON.stringify({ value }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["economy"] });
      qc.invalidateQueries({ queryKey: ["miner"] }); // цена попытки зависит от настроек
    },
  });
}

export type InboxSubmission = {
  id: number;
  task_id: number;
  user_id: number;
  status: string;
  proof_text: string | null;
  proof_url: string | null;
  review_note: string | null;
  proof_image_id?: number | null;
  proof_image_state?: "available" | "deleted" | null;
  proof_delete_after?: string | null;
  username?: string | null;
  first_name?: string | null;
};

export function usePendingSubmissions(enabled = true, refetchInterval?: number) {
  return useQuery({
    refetchInterval,
    queryKey: ["inbox", "submissions"],
    enabled,
    queryFn: () => api<InboxSubmission[]>("/api/v1/tasks/inbox/pending"),
  });
}

export function useReviewSubmission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      approve,
      note,
      rejectReason,
    }: {
      id: number;
      approve: boolean;
      note?: string | null;
      /** при отказе обязателен: low_quality | wrong_task | duplicate | forged | other */
      rejectReason?: string | null;
    }) =>
      api<InboxSubmission>(`/api/v1/tasks/submissions/${id}/review`, {
        method: "POST",
        body: JSON.stringify({ approve, note: note || null, reject_reason: approve ? null : rejectReason ?? null }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["inbox"] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function usePendingTaskApprovals(enabled = true, refetchInterval?: number) {
  return useQuery({
    refetchInterval,
    queryKey: ["inbox", "task-approvals"],
    enabled,
    queryFn: () => api<TaskOut[]>("/api/v1/tasks/approval/pending"),
    retry: false,
  });
}

export function useApproveTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) =>
      api<TaskOut>(`/api/v1/tasks/${taskId}/approve`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["inbox"] }),
  });
}

export function useRejectTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ taskId, reason, note }: { taskId: number; reason: string; note?: string | null }) =>
      api<TaskOut>(`/api/v1/tasks/${taskId}/reject`, {
        method: "POST",
        body: JSON.stringify({ reject_reason: reason, note: note || null }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["inbox"] }),
  });
}

export type WithdrawOut = {
  id: number;
  user_id: number;
  amount: string;
  wallet_address: string;
  status: string;
  admin_note: string | null;
  created_at: string;
  reviewed_at: string | null;
  /** выплата: payload выдан (status «sending»), хеш исходящего перевода (hex), когда подтверждена */
  payout_started_at?: string | null;
  tx_hash?: string | null;
  paid_at?: string | null;
  user_telegram_id?: number | null;
  username?: string | null;
  first_name?: string | null;
};

export type RecentWithdraw = { id: number; amount: string; status: string; created_at: string };

/** Очередь Кассы (`GET /withdraw/pending`): заявка плюс метка ручной проверки и сведения для неё. Игроку не отдаётся */
export type StaffWithdrawOut = WithdrawOut & {
  needs_review?: boolean;
  review_threshold_ton?: string;
  linked_wallet_address?: string | null;
  linked_wallet_linked_at?: string | null;
  /** null — кошелёк сейчас не привязан */
  linked_wallet_matches?: boolean | null;
  wallet_changes?: number;
  user_created_at?: string | null;
  recent_withdrawals?: RecentWithdraw[];
};

export type PayoutConfig = {
  enabled: boolean;
  payout_wallet: string;
  payout_wallet_raw: string | null;
  network: string;
  is_owner: boolean;
};

/** Кошелёк выплат (настройка «Выплаты TON») — Касса сверяет с ним подключённый кошелёк */
export function usePayoutConfig(enabled = true) {
  return useQuery({
    queryKey: ["withdraw", "payout-config"],
    enabled,
    queryFn: () => api<PayoutConfig>("/api/v1/withdraw/payout-config"),
    staleTime: 60_000,
  });
}

function useWithdrawMutation<V>(fn: (v: V) => Promise<WithdrawOut>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["withdraw"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

/** «Проверить»: сервер ищет перевод заявки среди исходящих кошелька выплат */
export function useCheckPayout() {
  return useWithdrawMutation((id: number) => api<WithdrawOut>(`/api/v1/withdraw/${id}/check`, { method: "POST" }));
}

/** Запасной путь: хеш перевода, сервер проверяет его через toncenter */
export function useVerifyPayoutHash() {
  return useWithdrawMutation(({ id, txHash }: { id: number; txHash: string }) =>
    api<WithdrawOut>(`/api/v1/withdraw/${id}/verify-hash`, { method: "POST", body: JSON.stringify({ tx_hash: txHash }) }),
  );
}

export function usePendingWithdrawals(enabled = true, refetchInterval?: number) {
  return useQuery<StaffWithdrawOut[]>({
    refetchInterval,
    queryKey: ["withdraw", "pending"],
    enabled,
    queryFn: () => api<StaffWithdrawOut[]>("/api/v1/withdraw/pending"),
  });
}

export function useReviewWithdraw() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      approve,
      note,
      unverified = false,
    }: {
      id: number;
      approve: boolean;
      note?: string | null;
      /** approve без доказательства перевода — только владелец, с заметкой */
      unverified?: boolean;
    }) =>
      api<WithdrawOut>(`/api/v1/withdraw/${id}/review`, {
        method: "POST",
        body: JSON.stringify({ approve, note: note || null, unverified }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["withdraw"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useMyWithdrawals() {
  return useQuery({
    queryKey: ["withdraw", "mine"],
    queryFn: () => api<WithdrawOut[]>("/api/v1/withdraw/mine"),
  });
}

export type HelpFacts = {
  deposit: { enabled: boolean; min_ton: string; max_ton: string };
  /** Общие лимиты вывода (0 — выключено). Старый сервер шлёт только min_ton. */
  withdraw: {
    min_ton: string;
    max_per_request_ton?: string;
    daily_per_user_ton?: string;
    cooldown_hours?: number;
    linked_wallet_only?: boolean;
  };
  ads: { min_level: number; min_days: number; max_days: number; price_per_day: Record<string, string> };
  arena: { commission_bp: number; commission_percent: string; stake_ton: string; fill_timeout_s: number };
  visit: { reward_ton: string; commission_bp: number; commission_percent: string };
  /** Старый сервер блоков miner/daily не шлёт — экран тогда молчит про эти суммы. */
  miner?: {
    base_rate_ton_per_hour: string;
    caps: { power: number; capacity: number; acceleration: number; luck: number; stability: number };
    level_max: number;
    boost_base_ton: string;
    boost_step_ton: string;
    boost_chance_percent: string;
  };
  daily?: {
    days: string[];
    min_ton: string;
    max_ton: string;
    week_total_ton: string;
  };
  /** Старый сервер блок referral не шлёт — экран тогда молчит про сумму и уровень. */
  referral?: {
    reward_ton: string;
    target_level: number;
  };
};

export type ReferralInvitee = {
  id: number;
  name: string;
  username: string | null;
  invited_at: string | null;
  level: number;
  xp: number;
  progress_pct: number;
  xp_current: number;
  xp_target: number;
  status: "in_progress" | "rewarded" | string;
  awarded_ton: string | null;
  awarded_at: string | null;
};

export type ReferralsOut = {
  ref_code: string;
  bot_username: string | null;
  invite_url: string | null;
  reward_ton: string;
  target_level: number;
  total_invited: number;
  rewarded_count: number;
  in_progress_count: number;
  total_earned_ton: string;
  invitees: ReferralInvitee[];
};

/** Сводка приглашений текущего игрока. Ошибка не подменяется умолчаниями. */
export function useReferrals() {
  return useQuery({
    queryKey: ["referrals"],
    queryFn: () => api<ReferralsOut>("/api/v1/referrals"),
    retry: false,
    staleTime: 15_000,
    refetchOnMount: "always",
  });
}

export type PlayerRelease = { number: number; date: string; items: string[] };

export function useReleaseHistory() {
  return useQuery({
    queryKey: ["releases", "history"],
    queryFn: () => api<{ items: PlayerRelease[] }>("/api/v1/releases/history"),
    retry: false,
    staleTime: 30_000,
  });
}

/** Числа для «Помощи». Ошибка не подменяется умолчаниями — экран тогда молчит про суммы. */
export function useHelpFacts() {
  return useQuery({
    queryKey: ["help"],
    queryFn: () => api<HelpFacts>("/api/v1/help"),
    retry: false,
    // коротко: остаток на сегодня и пауза меняются после каждой заявки; форма ещё и перечитывает их при открытии
    staleTime: 15_000,
    refetchOnMount: "always",
  });
}

/** `linked_wallet_only` — владелец включил «только на привязанный кошелёк»; старый сервер поля не шлёт (тогда форма адрес не запирает) */
export type WithdrawLimits = WithdrawLimitsData;

/** Условия вывода (минимум). Старый сервер без адреса — null, форма тогда не знает минимума. */
export function useWithdrawLimits() {
  return useQuery({
    queryKey: ["withdraw", "limits"],
    queryFn: () => api<WithdrawLimits>("/api/v1/withdraw/limits"),
    retry: false,
    staleTime: 5 * 60_000,
  });
}

export type PromoRedeemOut = {
  code: string;
  reward_ton: string;
  reward_xp: number;
  reward_focus: number;
};

export function usePromoRedeem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (code: string) =>
      api<PromoRedeemOut>("/api/v1/promo/redeem", {
        method: "POST",
        body: JSON.stringify({ code: code.trim() }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }),
  });
}

/** Секретный промокод «Прогулки»: что видно в локации сейчас (только код, без расписания). Опрос — пока открыта «Прогулка». */
export function useCitySignal(district: string, enabled: boolean) {
  return useQuery({
    queryKey: ["city-signal", district],
    queryFn: () => api<{ code: string | null }>(`/api/v1/city/signal?district=${encodeURIComponent(district)}`),
    enabled,
    refetchInterval: 30_000,
    staleTime: 0,
    retry: 0,
  });
}

export type SecretPromo = {
  id: number;
  code: string;
  reward_ton: string;
  max_uses: number;
  used_count: number;
  days: number;
  per_day: number;
  appearances_total: number;
  appearances_done: number;
  status: "active" | "exhausted" | "finished" | "disabled";
  created_at: string;
  ends_at: string;
};

export function useSecretPromos() {
  return useQuery({ queryKey: ["owner", "secret-promos"], queryFn: () => api<SecretPromo[]>("/api/v1/owner/secret-promos") });
}

export function useSecretPromoCreate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { code: string; reward_ton: string; max_uses: number; days: number; per_day: number }) =>
      api<SecretPromo>("/api/v1/owner/secret-promos", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["owner", "secret-promos"] }),
  });
}

export function useSecretPromoDisable() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api<SecretPromo>(`/api/v1/owner/secret-promos/${id}/disable`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["owner", "secret-promos"] }),
  });
}

export type PromoCreateOut = {
  id: number;
  code: string;
  is_active: boolean;
};

export function usePromoCreate() {
  return useMutation({
    mutationFn: (body: {
      code: string;
      reward_ton?: string | number;
      reward_xp?: number;
      reward_focus?: number;
      max_uses?: number | null;
    }) =>
      api<PromoCreateOut>("/api/v1/promo/create", {
        method: "POST",
        body: JSON.stringify(body),
      }),
  });
}

export type TaskCreateBody = {
  title: string;
  description: string;
  reward?: string | number | null;
  total_slots: number;
  task_type?: string;
  target_url?: string | null;
  min_level?: number;
  xp_reward?: number | null;
  publish?: boolean;
  commission_bp?: number | null;
  partner_telegram_id?: number | null;
  proof_required?: boolean;
};

export type TaskQuote = {
  task_type: string;
  reward: string;
  xp: number;
  payout: string;
  commission: string;
  total: string;
  commission_bp: number;
  slots: number;
};

export type TaskQuoteReq = {
  task_type: "visit" | "campaign" | "partner";
  total_slots: number;
  reward?: string;
  commission_bp?: number | null;
};

function quoteReqValid(r: TaskQuoteReq | null): r is TaskQuoteReq {
  if (!r || !(r.total_slots >= 1 && r.total_slots <= 10000)) return false;
  if (r.task_type === "campaign" || r.task_type === "partner") return !!r.reward && Number(r.reward) > 0;
  return true;
}

/** Живая цена (visit по тарифу, campaign с ручной наградой): debounce 250 мс */
export function useTaskQuote(req: TaskQuoteReq | null) {
  const key = req ? JSON.stringify(req) : null;
  const [debounced, setDebounced] = useState<string | null>(key);
  useEffect(() => {
    if (key == null) {
      setDebounced(null);
      return;
    }
    const t = window.setTimeout(() => setDebounced(key), 250);
    return () => window.clearTimeout(t);
  }, [key]);
  const parsed: TaskQuoteReq | null = debounced ? JSON.parse(debounced) : null;
  return useQuery({
    queryKey: ["tasks", "quote", debounced],
    enabled: quoteReqValid(parsed),
    queryFn: () =>
      api<TaskQuote>("/api/v1/tasks/quote", {
        method: "POST",
        body: debounced!,
      }),
    staleTime: 15_000,
    retry: false,
  });
}

export function useCreateTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TaskCreateBody) =>
      api<TaskDetail>("/api/v1/tasks", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["inbox"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function usePublishTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) =>
      api<TaskDetail>(`/api/v1/tasks/${taskId}/publish`, { method: "POST" }),
    onSuccess: (_data, taskId) => {
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["task", taskId] });
      qc.invalidateQueries({ queryKey: ["inbox"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export type OwnerStats = {
  total_users: number;
  registrations_today: number;
};

export function useOwnerStats() {
  return useQuery({
    queryKey: ["owner", "stats"],
    queryFn: () => api<OwnerStats>("/api/v1/admin/stats"),
  });
}

export type PromoListItem = {
  id: number;
  code: string;
  reward_ton: string;
  reward_xp: number;
  reward_focus: number;
  max_uses: number | null;
  used_count: number;
  is_active: boolean;
  created_at: string;
};

export function usePromoList() {
  return useQuery({
    queryKey: ["owner", "promos"],
    queryFn: () => api<PromoListItem[]>("/api/v1/promo/list"),
  });
}

/* ---------- Deploy (owner + deployers) ---------- */

const isLive = (j?: DeployJob | null) => j?.status === "queued" || j?.status === "running";

export function useDeployOverview(enabled = true) {
  return useQuery({
    queryKey: ["deploy", "overview"],
    queryFn: () => api<DeployOverview>("/api/v1/admin/deploy/overview?target=test"),
    enabled,
    refetchInterval: (q) => (isLive(q.state.data?.active) ? 3000 : 60000),
  });
}

export function useDeployJobs(enabled = true) {
  return useQuery({
    queryKey: ["deploy", "jobs"],
    queryFn: () => api<DeployJob[]>("/api/v1/admin/deploy/jobs?limit=10"),
    enabled,
  });
}

export function useDeployJob(id: string | null | undefined) {
  return useQuery({
    queryKey: ["deploy", "job", id],
    queryFn: () => api<DeployJob>(`/api/v1/admin/deploy/jobs/${id}?lines=120`),
    enabled: !!id,
    refetchInterval: (q) => (isLive(q.state.data) || !q.state.data ? 2000 : false),
  });
}

export function useDeployCheck() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<DeployOverview>("/api/v1/admin/deploy/overview?target=test&refresh=true"),
    onSuccess: (data) => qc.setQueryData(["deploy", "overview"], data),
  });
}

export function useDeployRequest() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { target: "test" | "prod"; force?: boolean }) =>
      api<DeployJob>("/api/v1/admin/deploy", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["deploy"] }),
  });
}

export type ReleaseNotesDraft = { notes_ru: string; notes_en: string };

export function useReleaseNotes(enabled = true) {
  return useQuery({
    queryKey: ["deploy", "release-notes"],
    queryFn: () => api<ReleaseNotesDraft & { last: unknown }>("/api/v1/admin/deploy/release-notes"),
    enabled,
  });
}

export function useSaveReleaseNotes() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ReleaseNotesDraft) =>
      api<ReleaseNotesDraft>("/api/v1/admin/deploy/release-notes", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["deploy", "release-notes"] }),
  });
}

export function useDeployers(enabled = true) {
  return useQuery({
    queryKey: ["deploy", "deployers"],
    queryFn: () => api<DeployerOut[]>("/api/v1/admin/deploy/deployers"),
    enabled,
  });
}

export function useSetDeployer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { telegram_id: number; is_deployer: boolean }) =>
      api("/api/v1/admin/roles", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["deploy", "deployers"] }),
  });
}

/* ---------- Роли: владельцы и админы ---------- */

export function useRolesStaff(enabled = true) {
  return useQuery({
    queryKey: ["roles", "staff"],
    queryFn: () => api<StaffOut>("/api/v1/admin/roles/staff"),
    enabled,
  });
}

/** Поиск по @username (начало) или точному Telegram ID; пустой запрос не уходит на сервер */
export function useUserSearch(q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: ["roles", "search", query],
    queryFn: () => api<UserSearchRow[]>(`/api/v1/admin/users/search?q=${encodeURIComponent(query)}`),
    enabled: query.replace(/^@/, "").length > 0,
    staleTime: 15000,
  });
}

export function useSetRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { telegram_id: number; is_admin?: boolean; is_owner?: boolean }) =>
      api("/api/v1/admin/roles", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["roles"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

// ── «Башня» ──
export function useTowerMe() {
  return useQuery({
    queryKey: ["tower", "me"],
    queryFn: async () => {
      const r = await api<TowerStatus>("/api/v1/tower/me");
      setServerClock(r.server_time);
      return r;
    },
    // попытки могли смениться (полночь по Москве, игра с другого устройства) — смотрим заново при каждом открытии
    refetchOnMount: "always",
  });
}

/** сколько мест показывает экран топа (сервер отдаёт до 100) */
export const TOWER_TOP_LIMIT = 50;

/** Топ месяца; `month` — «ГГГГ-ММ», без него — текущий месяц по Москве */
export function useTowerLeaderboard(month?: string, limit = TOWER_TOP_LIMIT) {
  return useQuery({
    queryKey: ["tower", "leaderboard", month ?? "current", limit],
    queryFn: async () => {
      const r = await api<TowerLeaderboard>(
        `/api/v1/tower/leaderboard?limit=${limit}${month ? `&month=${encodeURIComponent(month)}` : ""}`,
      );
      setServerClock(r.server_time);
      return r;
    },
    staleTime: 30_000,
  });
}

/** «Мои места»: место в каждом топе (Профиль, ссылка «Топ исполнителей» в Заработке) */
export function useRatingSummary() {
  return useQuery({
    queryKey: ["ratings", "summary"],
    queryFn: () => api<RatingSummary>("/api/v1/ratings/summary"),
    staleTime: 60_000,
  });
}

/** Топ по уровню / заданиям / друзьям; без `period` сервер берёт период по умолчанию для топа */
export function useRating(kind: RatingKind, period?: RatingPeriod) {
  return useQuery({
    queryKey: ["ratings", kind, period ?? "default"],
    queryFn: async () => {
      const r = await api<RatingBoard>(`/api/v1/ratings/${kind}?limit=50${period ? `&period=${period}` : ""}`);
      setServerClock(r.server_time);
      return r;
    },
    staleTime: 60_000,
  });
}

/** «Призы Башни» в Кассе — только владельцу */
export function useTowerPrizesAdmin(enabled: boolean) {
  return useQuery({
    queryKey: ["tower", "prizes-admin"],
    queryFn: () => api<TowerPrizesAdmin>("/api/v1/tower/admin/prizes"),
    enabled,
  });
}

export type TowerPrizeAction =
  | { kind: "close"; month?: string }
  | { kind: "pay" | "void" | "approve"; id: number }
  | { kind: "pay-all"; monthId: number };

function prizeActionPath(a: TowerPrizeAction): string {
  const base = "/api/v1/tower/admin/prizes";
  if (a.kind === "close") return `${base}/close`;
  if (a.kind === "pay-all") return `${base}/months/${a.monthId}/pay-all`;
  return `${base}/results/${a.id}/${a.kind}`;
}

/** Закрыть месяц / выплатить / аннулировать / одобрить: сервер отвечает свежим списком */
export function useTowerPrizeAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: TowerPrizeAction) =>
      api<TowerPrizesAdmin>(prizeActionPath(a), {
        method: "POST",
        body: JSON.stringify(a.kind === "close" ? { month: a.month ?? null } : {}),
      }),
    onSuccess: (r) => {
      qc.setQueryData(["tower", "prizes-admin"], r);
      // статусы призов на вкладке «Прошлый» поменялись
      void qc.invalidateQueries({ queryKey: ["tower", "leaderboard"] });
    },
  });
}

export function useTowerStart() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<TowerStart>("/api/v1/tower/start", { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (r) => qc.setQueryData(["tower", "me"], r.status),
    // 409 «попыток нет» — подтянуть актуальный статус, экран покажет сообщение
    onError: () => qc.invalidateQueries({ queryKey: ["tower", "me"] }),
  });
}

export function useTowerFinish() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { game_id: number; taps: number[]; score: number }) =>
      api<TowerFinish>("/api/v1/tower/finish", { method: "POST", body: JSON.stringify(v) }),
    onSuccess: (r) => {
      qc.setQueryData(["tower", "me"], r.status);
      // новый рекорд мог сдвинуть место в топе
      if (r.new_best) void qc.invalidateQueries({ queryKey: ["tower", "leaderboard"] });
    },
  });
}

export type WalletInfo = {
  enabled: boolean;
  network: string;
  wallet: { address: string; wallet_app: string | null; linked_at: string } | null;
};

export function useWallet() {
  return useQuery({
    queryKey: ["wallet"],
    queryFn: () => api<WalletInfo>("/api/v1/wallet"),
  });
}

export function useWalletLink() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: unknown) => api("/api/v1/wallet/link", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["wallet"] }),
  });
}

export function useWalletUnlink() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api("/api/v1/wallet/unlink", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["wallet"] }),
  });
}


export type DepositInfo = {
  enabled: boolean;
  project_address: string;
  memo: string;
  min_ton: string;
  network: string;
};

export function useDepositInfo() {
  return useQuery({
    queryKey: ["deposits", "info"],
    queryFn: () => api<DepositInfo>("/api/v1/deposits/info"),
  });
}

export function useMyDeposits() {
  return useQuery({
    queryKey: ["deposits", "mine"],
    queryFn: () => api<{ id: number; amount_ton: string; status: string; created_at: string }[]>("/api/v1/deposits/mine"),
  });
}

export type AdminDeposit = {
  id: number;
  tx_hash: string;
  amount_ton: string;
  status: "unmatched" | "below_min" | "credited" | "manual" | "ignored";
  memo: string | null;
  comment: string | null;
  from_address: string | null;
  user_id: number | null;
  utime: number | null;
  created_at: string;
};

/** Касса → «Пополнения»: незачисленные переводы (без мемо или меньше минимума) */
export function useAdminDeposits(enabled = true) {
  return useQuery({
    queryKey: ["deposits", "admin"],
    queryFn: () => api<AdminDeposit[]>("/api/v1/deposits"),
    enabled,
  });
}

/** Зачислить перевод вручную (только владелец) — через balance.credit на сервере */
export function useAssignDeposit() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, telegram_id, note }: { id: number; telegram_id: number; note?: string | null }) =>
      api<{ id: number; status: string; amount_ton: string }>(`/api/v1/deposits/${id}/assign`, {
        method: "POST",
        body: JSON.stringify({ telegram_id, note: note || null }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["deposits", "admin"] }),
  });
}

/** История баланса (GET /balance/history): журнал balance_history с видом операции и статусом вывода */
export type HistoryFilter = "all" | "deposits" | "withdrawals" | "earnings" | "spending";

export type HistoryItem = {
  id: number | string;
  kind: string;
  group: "deposits" | "withdrawals" | "earnings" | "spending";
  label: string;
  detail: string | null;
  /** со знаком: «-1.5» — списание */
  amount: string;
  balance_after: string | null;
  created_at: string;
  status: string | null;
  status_label: string | null;
  /** выплаченный вывод: ссылка на перевод в tonviewer */
  tx_url?: string | null;
};

export type HistoryPage = { items: HistoryItem[]; next_cursor: number | null; pending: HistoryItem[] };

export const historyUrl = (filter: HistoryFilter, cursor?: number | null, limit = 30) =>
  `/api/v1/balance/history?filter=${filter}&limit=${limit}${cursor ? `&cursor=${cursor}` : ""}`;

export function useBalanceHistory(filter: HistoryFilter) {
  return useInfiniteQuery({
    queryKey: ["balance", "history", filter],
    queryFn: ({ pageParam }) => api<HistoryPage>(historyUrl(filter, pageParam)),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

/** Последние операции для экрана «Кошелёк» */
export function useRecentHistory(limit = 3) {
  return useQuery({
    queryKey: ["balance", "recent", limit],
    queryFn: () => api<HistoryPage>(historyUrl("all", null, limit)),
  });
}

// ── Управление заданиями (владелец) ──────────────────────────────────────────

export type OwnerAction = {
  id: number;
  action: string;
  mode: string | null;
  actor_id: number | null;
  creator_delta: string;
  platform_delta: string;
  details: string | null;
  created_at: string | null;
};

export type OwnerTaskSummary = {
  task: TaskDetail;
  pending: number;
  paid_out: string;
  creator_payout: string;
  creator_commission: string;
  platform_payout: string;
  charged: string;
  refundable: string;
  commission_bp: number;
  log: OwnerAction[];
};

export type ManageOut = {
  task: TaskDetail;
  already: boolean;
  creator_delta: string;
  platform_delta: string;
  note: string | null;
};

export function useOwnerTaskSummary(taskId: number, enabled: boolean) {
  return useQuery({
    queryKey: ["task", taskId, "owner"],
    queryFn: () => api<OwnerTaskSummary>(`/api/v1/tasks/${taskId}/owner`),
    enabled: enabled && taskId > 0,
  });
}

export function useOwnerTasks(status: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["tasks", "owner", status],
    queryFn: () =>
      api<TaskDetail[]>(`/api/v1/tasks/owner/all${status ? `?status=${encodeURIComponent(status)}` : ""}`),
    enabled,
  });
}

function useOwnerTaskMutation<B>(taskId: number, path: string, method = "POST") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: B) =>
      api<ManageOut>(`/api/v1/tasks/${taskId}/${path}`, {
        method,
        body: body == null ? undefined : JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["task", taskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
      qc.invalidateQueries({ queryKey: ["balance"] });
    },
  });
}

export const useOwnerCancel = (taskId: number) => useOwnerTaskMutation<null>(taskId, "owner/cancel");
export const useOwnerViolation = (taskId: number) =>
  useOwnerTaskMutation<{ reason?: string }>(taskId, "owner/violation");
export const useOwnerAddSlots = (taskId: number) =>
  useOwnerTaskMutation<{ count: number; mode: "charge" | "free" }>(taskId, "owner/add-slots");
export const useOwnerPrice = (taskId: number) =>
  useOwnerTaskMutation<{ reward: string; mode: "creator" | "absorb" }>(taskId, "owner/price");

export type TaskPatch = {
  title?: string;
  description?: string;
  target_url?: string | null;
  xp_reward?: number;
};

export function useTaskUpdate(taskId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TaskPatch) =>
      api<TaskDetail>(`/api/v1/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["task", taskId] });
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}


// ── Реклама в городе: витрина на сегодня и события «Прогулки» ─────────────────

export type CityAdPalette = "cyan" | "magenta" | "amber" | "mint" | "violet";
export type CityAdOnBoard = {
  id: number;
  title: string;
  subtitle: string | null;
  body: string | null;
  link_url: string | null;
  link_kind: "telegram" | "web" | null;
  color: CityAdPalette | string;
  until: string;
  /** картинка экрана на фасаде (одобрена вместе с объявлением), путь API; нет — экран только с текстом */
  image_url?: string | null;
};
export type CityAdSpotOnBoard = {
  key: string;
  format: CityAdFormat;
  /** район места: centre | rows | port */
  district?: string;
  title: string;
  on_sale: boolean;
  price_day: string | null;
  ad: CityAdOnBoard | null;
};
export type CityAdFormat = "line" | "banner" | "neon" | "facade_screen";
export type CityAdLimits = { title_max: number; subtitle_max?: number };
export type CityAdsBoard = {
  day: string;
  /** район витрины (centre — по умолчанию) */
  district?: string;
  spots: CityAdSpotOnBoard[];
  palette: Record<string, string>;
  /** цены типов мест за сутки (TON строкой): line / banner / neon / facade_screen */
  prices?: Record<string, string>;
  /** покупка: уровень, сроки и длина текста — из настройки city_ads (PR 5) */
  min_level?: number;
  min_days?: number;
  max_days?: number;
  body_max?: number;
  limits?: Partial<Record<CityAdFormat, CityAdLimits>>;
  /** на сервере можно загрузить картинку на экран фасада (false — только текст) */
  image_upload?: boolean;
};

/** Публичная витрина GET /api/v1/city-ads: одобренные объявления на сегодня (МСК). */
export function useCityAds(enabled = true) {
  return useQuery({
    queryKey: ["city-ads"],
    queryFn: () => api<CityAdsBoard>("/api/v1/city-ads"),
    staleTime: 60_000,
    retry: 0,
    enabled,
  });
}

/** Витрина района (?district=rows|port): места района и их цены за сутки — для самопрезентации свободных мест. */
export function useDistrictAds(district: string, enabled = true) {
  return useQuery({
    queryKey: ["city-ads", district],
    queryFn: () => api<CityAdsBoard>(`/api/v1/city-ads?district=${encodeURIComponent(district)}`),
    staleTime: 5 * 60_000,
    retry: 0,
    enabled,
  });
}

export type CityAdEventKind = "impression" | "open" | "click";
const sentEvents = new Set<string>();

/** Событие «Прогулки» (сервер считает раз в сутки на человека); в пределах сессии повтор не отправляется. */
export function sendCityAdEvent(adId: number, kind: CityAdEventKind, day: string) {
  const key = `${day}:${adId}:${kind}`;
  if (sentEvents.has(key)) return;
  sentEvents.add(key);
  void api(`/api/v1/city-ads/${adId}/events`, { method: "POST", body: JSON.stringify({ kind }) }).catch(() => {
    sentEvents.delete(key); // не дошло — можно повторить позже
  });
}


// ── Реклама в городе: покупка, «Мои объявления», модерация (PR 5) ───────────

export type CityAdContentIn = {
  title?: string;
  subtitle?: string;
  body?: string;
  link_url?: string;
  color?: string;
};
export type CityAdQuoteIn = CityAdContentIn & { spot: string; start: string; days: number; district?: string };
export type CityAdQuote = {
  spot: string;
  format: CityAdFormat;
  start: string;
  end: string;
  days: number;
  price_day: string;
  total: string;
  price_day_nano: number;
  total_nano: number;
  available: boolean;
  occupied: string[];
  busy: string[];
  next_free: string | null;
  earliest: string;
  latest: string;
  content: {
    title: string | null;
    subtitle: string | null;
    body: string | null;
    link_url: string | null;
    link_kind: "telegram" | "web" | null;
    color: string | null;
  } | null;
};
export type CityAdStatus = "pending" | "approved" | "rejected" | "cancelled" | "expired";
export type CityAdStats = { impression?: number; open?: number; click?: number };
export type CityAdMine = {
  id: number;
  spot: string;
  /** район места (centre | rows | port) и его название по-русски */
  district?: string;
  spot_title?: string;
  format: CityAdFormat;
  status: CityAdStatus | string;
  title: string;
  subtitle: string | null;
  body: string | null;
  link_url: string | null;
  link_kind: "telegram" | "web" | null;
  color: string;
  start: string;
  end: string;
  days: number;
  price_day: string;
  total: string;
  paid: string;
  refunded: string;
  total_nano: number;
  paid_nano: number;
  refunded_nano: number;
  moderation_note: string | null;
  moderated: boolean;
  created_at: string | null;
  stats: CityAdStats | null;
  /** картинка экрана на фасаде — закрытый путь (автору и владельцу, с авторизацией) */
  image_url?: string | null;
};
export type CityAdOwner = CityAdMine & {
  advertiser_id: number;
  revenue_nano: number;
  held_nano: number;
  link_changed_at: string | null;
  image_changed_at?: string | null;
};
export type CityAdModeration = { items: CityAdOwner[]; revenue_total: string; revenue_total_nano: number };

/**
 * Живой расчёт POST /city-ads/quote: цена, занятые сутки, ближайшая свободная дата и (если передан текст) его проверка.
 * Пока ждём новый ответ — показываем прошлый (цена не мигает). null — запрос не нужен.
 */
export function useCityAdQuote(body: CityAdQuoteIn | null, tag = "dates") {
  return useQuery({
    queryKey: ["city-ad-quote", tag, body],
    queryFn: () => api<CityAdQuote>("/api/v1/city-ads/quote", { method: "POST", body: JSON.stringify(body) }),
    enabled: !!body,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
    retry: 0,
  });
}

/** Купить показ: списание с баланса, объявление уходит на проверку. */
export function useCityAdBook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (
      body: Required<Pick<CityAdQuoteIn, "spot" | "start" | "days" | "title" | "color">> &
        CityAdContentIn & { district?: string; image_id?: number },
    ) =>
      api<CityAdMine>("/api/v1/city-ads", { method: "POST", body: JSON.stringify(body) }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["city-ad-quote"] });
      qc.invalidateQueries({ queryKey: ["city-ads-mine"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useMyCityAds(enabled = true) {
  return useQuery({
    queryKey: ["city-ads-mine"],
    queryFn: () => api<CityAdMine[]>("/api/v1/city-ads/mine"),
    enabled,
    retry: 0,
  });
}

/** Отменить своё объявление до проверки — полный возврат. */
export function useCityAdCancel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api<CityAdMine>(`/api/v1/city-ads/${id}/cancel`, { method: "POST" }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["city-ads-mine"] });
      qc.invalidateQueries({ queryKey: ["city-ad-quote"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

/** Сменить ссылку (одобренное снова уходит на проверку). */
export function useCityAdLink() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, link_url }: { id: number; link_url: string | null }) =>
      api<CityAdMine>(`/api/v1/city-ads/${id}/link`, { method: "PATCH", body: JSON.stringify({ link_url }) }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["city-ads-mine"] });
      qc.invalidateQueries({ queryKey: ["city-ads"] });
    },
  });
}

export type CityAdImageUp = { id: number; width: number; height: number; size: number; preview_url: string };

/** Картинка экрана на фасаде: сырые байты → сервер проверяет и пережимает в WebP 640×520 → id для брони или замены. */
export function useCityAdImageUpload() {
  return useMutation({
    mutationFn: (file: Blob) => apiUpload<CityAdImageUp>("/api/v1/city-ads/images", file),
  });
}

/** Заменить (image_id) или убрать (null) картинку экрана; новая картинка — снова на проверку. */
export function useCityAdSetImage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, image_id }: { id: number; image_id: number | null }) =>
      api<CityAdMine>(`/api/v1/city-ads/${id}/image`, { method: "PUT", body: JSON.stringify({ image_id }) }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["city-ads-mine"] });
      qc.invalidateQueries({ queryKey: ["city-ads"] });
    },
  });
}

/** Закрытая картинка (превью автору, модерация владельцу): blob с авторизацией → object URL. */
export function useAuthImage(path: string | null | undefined) {
  const q = useQuery({
    queryKey: ["auth-image", path],
    queryFn: () => apiBlob(path!),
    enabled: !!path,
    staleTime: Infinity,
    gcTime: 60_000,
    retry: false,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!q.data) {
      setUrl(null);
      return;
    }
    const u = URL.createObjectURL(q.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [q.data]);
  return { url, isLoading: q.isLoading, error: q.error };
}

/** Владелец: объявления по статусу + доход платформы с рекламы. */
export function useCityAdModeration(status: CityAdStatus, enabled = true) {
  return useQuery({
    queryKey: ["city-ads-moderation", status],
    queryFn: () => api<CityAdModeration>(`/api/v1/city-ads/moderation?status=${status}`),
    enabled,
    retry: 0,
  });
}

function useOwnerAdAction<V>(fn: (v: V) => Promise<CityAdOwner>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["city-ads-moderation"] });
      qc.invalidateQueries({ queryKey: ["city-ads"] });
    },
  });
}

export const useCityAdApprove = () =>
  useOwnerAdAction((id: number) => api<CityAdOwner>(`/api/v1/city-ads/${id}/approve`, { method: "POST" }));

/** Отклонить на проверке или снять одобренное (возврат за непоказанные сутки — на сервере). */
export const useCityAdReject = () =>
  useOwnerAdAction(({ id, note }: { id: number; note: string }) =>
    api<CityAdOwner>(`/api/v1/city-ads/${id}/reject`, { method: "POST", body: JSON.stringify({ note: note || null }) }),
  );

/* ── ошибки клиента (P6), только владелец ── */
export type ClientErrorItem = {
  id: number;
  kind: "error" | "rejection" | "render";
  message: string;
  route: string | null;
  build: string | null;
  platform: string | null;
  count: number;
  users: number;
  first_seen_at: string;
  last_seen_at: string;
  stack?: string | null;
};
export type ClientErrorsOut = { groups: number; events: number; groups_24h: number; groups_7d: number; items: ClientErrorItem[] };
export type ClientErrorsScope = "recent" | "all";

export function useClientErrors(scope: ClientErrorsScope = "recent") {
  const qs = scope === "recent" ? "?days=7" : "?scope=all";
  return useQuery({
    queryKey: ["owner", "client-errors", scope],
    queryFn: () => api<ClientErrorsOut>(`/api/v1/client-errors${qs}`),
  });
}

export function useClientErrorDetail(id: number | null) {
  return useQuery({
    queryKey: ["owner", "client-errors", id],
    queryFn: () => api<ClientErrorItem>(`/api/v1/client-errors/${id}`),
    enabled: id != null,
  });
}

export function useClientErrorsClear() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id?: number) => api<{ deleted: number }>(id != null ? `/api/v1/client-errors/${id}` : "/api/v1/client-errors", { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["owner", "client-errors"] }),
  });
}

/* ── знакомство игрока: что уже показано (сервер, для всех устройств) ── */
export type OnboardingPatch = { intro_done?: boolean; hint?: string; reset?: boolean; owner_tour_done?: boolean };

export function useOnboardingSave() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OnboardingPatch) =>
      api<NonNullable<MeOut["onboarding"]>>("/api/v1/me/onboarding", { method: "PUT", body: JSON.stringify(body) }),
    // сразу в кэш me: подсказка не должна мигнуть снова, пока идёт запрос
    onMutate: (body: OnboardingPatch) => {
      qc.setQueryData<MeOut>(["me"], (m) => {
        if (!m) return m;
        const prev = m.onboarding ?? { intro_done: false, hints: [] as string[], owner_tour_done: false };
        const cur = body.reset
          ? { intro_done: false, hints: [] as string[], owner_tour_done: !!prev.owner_tour_done }
          : prev;
        const next = {
          intro_done: body.intro_done ?? cur.intro_done,
          hints: body.hint && !cur.hints.includes(body.hint) ? [...cur.hints, body.hint] : cur.hints,
          owner_tour_done: body.owner_tour_done ?? !!cur.owner_tour_done,
        };
        return { ...m, onboarding: next };
      });
    },
    onSuccess: (st) => qc.setQueryData<MeOut>(["me"], (m) => (m ? { ...m, onboarding: st } : m)),
  });
}


/* ── дашборд «Касса» (вкладка «Сводка» в кабинете владельца) ── */
export type KassaPeriod = "today" | "7d" | "30d" | "all";

export type KassaOnchainWallet = {
  key: "deposit" | "payout" | "shared";
  label: string;
  balance_ton: string;
};

export type KassaOnchain = {
  status: "ok" | "unavailable" | "unconfigured";
  network: string;
  total_ton: string | null;
  wallets: KassaOnchainWallet[];
  fetched_at: string | null;
  cached: boolean;
  note: string | null;
};

export type KassaSummaryOut = {
  period: KassaPeriod;
  period_start: string | null;
  generated_at: string;
  money: {
    deposits_ton: string;
    withdrawals_paid_ton: string;
    net_flow_ton: string;
    all_time_deposits_ton: string;
    all_time_withdrawals_paid_ton: string;
    internal_balance_ton: string;
    onchain_balance_ton: string | null;
    diff_ton: string | null;
    onchain: KassaOnchain;
  };
  income: {
    task_commissions_ton: string;
    partner_fees_ton: string;
    city_ads_ton: string;
    arena_commission_ton: string;
    upgrade_burn_ton: string;
    total_ton: string;
  };
  payouts: {
    miner_ton: string;
    daily_ton: string;
    prize_wheel_ton: string;
    promo_ton: string;
    achievement_ton: string;
    tower_prize_ton: string;
    platform_tasks_ton: string;
    total_ton: string;
  };
  net_economy_ton: string;
  liabilities: {
    user_balances_ton: string;
    withdraw_holds_ton: string;
    task_escrow_ton: string;
    arena_holds_ton: string;
    city_ads_holds_ton: string;
    miner_pending_ton: string;
    achievements_pending_ton: string;
    tower_prizes_unpaid_ton: string;
    total_ton: string;
  };
  queues: {
    withdraw_pending_count: number;
    withdraw_pending_ton: string;
    withdraw_large_count: number;
    withdraw_large_threshold_ton: string;
    deposits_unmatched_count: number;
    deposits_unmatched_ton: string;
  };
  reserve: {
    target_pct: number;
    ratio_pct: number | null;
    status: "ok" | "warn" | "low" | "no_liabilities";
    source: "onchain" | "internal";
    base_ton: string;
    liabilities_ton: string;
  };
};

export function useOwnerKassa(period: KassaPeriod, enabled = true) {
  return useQuery({
    queryKey: ["owner", "kassa", period],
    queryFn: () => api<KassaSummaryOut>(`/api/v1/admin/kassa?period=${period}`),
    enabled,
    staleTime: 30_000,
  });
}

export function useOwnerKassaRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (period: KassaPeriod) =>
      api<KassaSummaryOut>(`/api/v1/admin/kassa?period=${period}&refresh=1`),
    onSuccess: (data, period) => {
      qc.setQueryData(["owner", "kassa", period], data);
    },
  });
}
