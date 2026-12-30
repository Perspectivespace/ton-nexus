import { festiveActive } from "@/lib/festive";
import { FestiveGarland } from "./FestiveGarland";
import { FestiveSnow } from "./FestiveSnow";

/** Снег и гирлянда. Вне сезона ничего не монтируется. */
export function FestiveSnowLayer() {
  if (!festiveActive()) return null;
  return <FestiveSnow />;
}

export function FestiveGarlandLayer() {
  if (!festiveActive()) return null;
  return <FestiveGarland />;
}
