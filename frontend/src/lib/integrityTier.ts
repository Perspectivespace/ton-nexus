/** Русские названия тиров «Честности» — как в integrity_rules.TIERS. */
export const INTEGRITY_TIER_RU: Record<string, string> = {
  exalted: "Превознесение",
  revered: "Почтение",
  honored: "Уважение",
  friendly: "Дружелюбие",
  neutral: "Нейтрально",
  unfriendly: "Настороженность",
  hostile: "Неприязнь",
};

export function integrityTierRu(tier: string | null | undefined): string {
  if (!tier) return "Нейтрально";
  return INTEGRITY_TIER_RU[tier] ?? tier;
}
