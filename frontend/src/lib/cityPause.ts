import type { MeOut } from "@/api/types";

/** Игрок, админ и амбассадор видят заглушку; владелец и деплоер работают дальше. */
export function cityPauseBlocks(me: Pick<MeOut, "city_paused" | "is_owner" | "can_deploy"> | null | undefined): boolean {
  if (!me?.city_paused) return false;
  return !me.is_owner && !me.can_deploy;
}

export function cityPauseStaff(me: Pick<MeOut, "is_owner" | "can_deploy"> | null | undefined): boolean {
  return !!me && (me.is_owner || me.can_deploy);
}

export function cityPauseToggleHref(me: Pick<MeOut, "is_owner" | "can_deploy"> | null | undefined): string {
  if (me?.is_owner) return "/owner#city-pause";
  return "/deploy#city-pause";
}
