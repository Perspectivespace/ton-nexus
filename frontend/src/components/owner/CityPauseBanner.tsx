import { Link } from "react-router-dom";
import { haptic } from "@/lib/haptics";
import { cityPauseToggleHref } from "@/lib/cityPause";
import type { MeOut } from "@/api/types";

/** Компактная плашка: город на паузе, видно только владельцу и деплоеру. */
export function CityPauseBanner({ me }: { me: MeOut }) {
  return (
    <Link to={cityPauseToggleHref(me)} className="cp-banner" onClick={() => haptic.tap()}>
      <span>Город на паузе (видно только владельцу и деплоеру)</span>
      <b>К паузе</b>
    </Link>
  );
}
