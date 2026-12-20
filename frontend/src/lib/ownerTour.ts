/**
 * Экскурсия «Гида владельца»: когда показывать четыре экрана.
 * Главное состояние — сервер (GET /me → onboarding.owner_tour_done).
 * Отметка tn-owner-tour на устройстве запасная: сервер недоступен или запись не дошла.
 */

export const OWNER_TOUR_KEY = "tn-owner-tour";

export type OwnerTourDecision = "show" | "hide" | "wait" | "resync" | "postpone";

export function ownerTourLocalDone(): boolean {
  try {
    return localStorage.getItem(OWNER_TOUR_KEY) === "1";
  } catch {
    return false;
  }
}

export function markOwnerTourDone() {
  try {
    localStorage.setItem(OWNER_TOUR_KEY, "1");
  } catch {
    /* нет доступа к хранилищу — решает сервер */
  }
}

/** Якорь из «Подробнее в гиде» или оглавления: любой непустой hash на /owner-guide. */
export function hasGuideAnchor(hash: string): boolean {
  return hash.replace(/^#/, "").trim().length > 0;
}

/**
 * Показывать ли экскурсию. Пока /me грузится — ждём.
 * Якорь (#card-… или #глава) не перебиваем: экскурсия откладывается.
 * Повтор по кнопке (replay) открывает экраны даже если уже пройдено и даже при якоре.
 */
export function ownerTourDecision(opts: {
  allowed: boolean;
  loading: boolean;
  meFailed: boolean;
  serverDone: boolean | undefined;
  localDone: boolean;
  hashAnchor: boolean;
  replay: boolean;
}): OwnerTourDecision {
  if (opts.replay) return opts.allowed && !opts.loading ? "show" : "wait";
  if (!opts.allowed) return opts.loading ? "wait" : "hide";
  if (opts.loading) return "wait";
  if (opts.hashAnchor) return "postpone";
  if (opts.serverDone === true) return "hide";
  if (opts.serverDone === false) return opts.localDone ? "resync" : "show";
  if (opts.meFailed) return opts.localDone ? "hide" : "show";
  return "wait";
}
