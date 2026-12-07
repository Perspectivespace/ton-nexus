import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { sendCityAdEvent, useDistrictAds } from "@/api/hooks";
import { AdCard } from "@/components/AdCard";
import { ArenaEntrySheet } from "@/components/ArenaEntrySheet";
import { pushBack } from "@/lib/backButton";
import { useArenaLobby } from "@/lib/arena/hooks";
import { arenaPosterModel } from "@/lib/arena/poster";
import { isPosterSpot } from "@/lib/cityAdBuy";
import { useCityPhase } from "@/lib/cityPhase";
import { DistrictCamera, type CamLayer } from "@/lib/districtCamera";
import { ARRIVE_MS, districtNav, neighbourOf } from "@/lib/districtNav";
import { DistrictStrip, EdgeHints, type EdgeHintsHandle } from "@/components/DistrictNav";
import { loadDistrict, preloadWhenIdle } from "@/lib/districtAssets";
import { startDistrictLife } from "@/lib/districtLife";
import { DistrictIdleAds } from "@/components/DistrictIdleAds";
import { SecretSignal } from "@/components/SecretSignal";
import {
  cameraXFor, DISTRICT_RU, isFinalArt, isSceneDistrict, LANES, layerBoxWidth, layersFor, lookFor, neighbours, panRange, restX, streetWidth,
  SURFACES, surfaceOnScreen, type SceneDistrict,
} from "@/lib/districts";
import type { LayerUrls } from "@/lib/districtAssets";
import { haptic } from "@/lib/haptics";
import { WebApp } from "@/lib/telegram";
import { lowEnd, motionAllowed, reducedMotion } from "@/lib/walkPrefs";
import "@/styles/districts.css";
import "@/styles/arena-district.css";
import { t } from "@/i18n";

/**
 * Экран района. Открыт всем игрокам: /district?d=rows|port|arena
 * (или прямой ссылкой с start_param «district-rows» / «district-port» / «district-arena»).
 * Полоска «Центр · Неон-ряды · Порт · Арена», протяжка за край улицы — к соседу, «Назад» — в Центр («Прогулка»),
 * «Выйти» — на главную. «Неон-ряды», «Порт» и «Арена» — финальный рисунок (файлы webp).
 *
 * PR 6b: касание купленного места — карточка объявления (показы, открытия и переходы считаются, как в Центре),
 * касание свободного — покупка этого места (/ads?district=…&spot=…).
 * PR 5 (Арена): тап по афише на фасаде — /arena; тап по воротам — карточка входа (/arena, /arena/history, очередь).
 * Живость Арены — те же разовые события, что у Рядов и Порта (шаттл и зритель на площади).
 * ?spot=<место> (ссылка из «Моих объявлений»): место за экраном — камера разово подъезжает к нему (requestAnimationFrame,
 * ~0.65 с; при «меньше движения» и на слабых устройствах — сразу), потом открывается карточка, если объявление в эфире.
 *
 * ?lite=1 — показать вариант слабого устройства; ?phase=dawn|day|dusk|night — фаза суток (как у города).
 */
export function District() {
  const [sp] = useSearchParams();
  const q = sp.get("d");
  const d: SceneDistrict = isSceneDistrict(q) ? q : "rows";
  return <DistrictScene key={d} district={d} forceLite={sp.get("lite") === "1"} focus={sp.get("spot")} />;
}

function useViewport() {
  const [vp, setVp] = useState(() => ({ vw: window.innerWidth, vh: window.innerHeight }));
  useEffect(() => {
    const on = () => setVp({ vw: window.innerWidth, vh: window.innerHeight });
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return vp;
}

/** проезд камеры к месту по ссылке, мс */
export const FOCUS_PAN_MS = 650;
export function DistrictScene({
  district,
  forceLite = false,
  focus = null,
}: {
  district: SceneDistrict;
  forceLite?: boolean;
  focus?: string | null;
}) {
  const navigate = useNavigate();
  const { phase } = useCityPhase();
  const look = lookFor(phase);
  const lite = useMemo(() => forceLite || lowEnd(), [forceLite]);
  const { vw, vh } = useViewport();
  const [urls, setUrls] = useState<LayerUrls | null>(null);
  const [failed, setFailed] = useState(false);
  const hostRef = useRef<HTMLDivElement>(null);
  const midRef = useRef<HTMLDivElement>(null);
  const frontRef = useRef<HTMLDivElement>(null);
  const camRef = useRef<DistrictCamera | null>(null);
  const hintsRef = useRef<EdgeHintsHandle>(null);
  const lastX = useRef<number | null>(null);
  const { data: ads } = useDistrictAds(district, !!SURFACES[district]);
  const lobby = useArenaLobby({ enabled: district === "arena", poll: 15_000 });
  const poster = useMemo(
    () =>
      district === "arena"
        ? arenaPosterModel({ lobby: lobby.data, status: lobby.isError ? "err" : lobby.data ? "ok" : "pending" })
        : null,
    [district, lobby.data, lobby.isError],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [entry, setEntry] = useState(false);
  const live = useMemo(
    () =>
      (ads?.spots ?? []).filter(
        (s) => s.ad && !isPosterSpot(s.key) && SURFACES[district]?.some((v) => v.spot === s.key),
      ),
    [ads, district],
  );
  const pickedSpot = live.find((s) => s.key === picked) ?? null;
  // касание места (камера — палец почти не сдвинулся; клавиатура — Enter):
  // афиша → /arena, ворота → карточка входа, реклама → карточка, свободное → покупка
  const act = useRef<(spot: string | null) => void>(() => {});
  act.current = (key) => {
    if (!key) {
      setPicked(null);
      setEntry(false);
      return;
    }
    if (key === "arena_facade") {
      haptic.tap();
      navigate("/arena");
      return;
    }
    if (key === "arena_gate") {
      haptic.tap();
      setPicked(null);
      setEntry(true);
      return;
    }
    if (isPosterSpot(key)) return;
    const s = ads?.spots.find((x) => x.key === key);
    if (s?.ad) {
      haptic.tap();
      setEntry(false);
      setPicked(key);
      return;
    }
    if (s && !s.on_sale) return;
    haptic.tap();
    navigate(`/ads?district=${district}&spot=${encodeURIComponent(key)}`);
  };

  const exit = () => navigate("/");
  const go = (to: Parameters<typeof districtNav.go>[1]) => districtNav.go(district, to, navigate);

  // слои текущего района — по требованию; смена фазы подменяет рисунок, когда новый уже декодирован
  useEffect(() => {
    let live = true;
    setFailed(false);
    loadDistrict(district, look.art, lite).then(
      (u) => live && setUrls(u),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [district, look.art, lite]);

  // соседний район — в простое, когда текущий уже на экране
  useEffect(() => {
    if (!urls) return;
    return preloadWhenIdle(() => {
      for (const n of neighbours(district)) void loadDistrict(n, look.art, lite).catch(() => undefined);
    });
  }, [urls, district, look.art, lite]);

  // экран района поверх всего: шапка скрыта, вертикальный свайп Telegram выключен, «Назад» — выход
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add("district-open");
    let swipes = false;
    try {
      if (WebApp?.platform !== "unknown" && WebApp.isVersionAtLeast("7.7") && WebApp.isVerticalSwipesEnabled) {
        swipes = true;
        WebApp.disableVerticalSwipes();
      }
    } catch {
      /* вне Telegram */
    }
    // «Назад» — на шаг по полоске: в Центр, в «Прогулку» (выйти совсем — кнопка «Выйти»)
    const off = pushBack(() => districtNav.go(district, "centre", navigate));
    return () => {
      off();
      root.classList.remove("district-open");
      try {
        if (swipes) WebApp.enableVerticalSwipes();
      } catch {
        /* вне Telegram */
      }
    };
  }, [navigate, district]);

  // камера: прямой вход — в точке покоя (около центра улицы); из соседнего района — проезд от ближнего края к ней (~0.6 с)
  useLayoutEffect(() => {
    const host = hostRef.current;
    if (!host || !urls) return;
    const layers = (): CamLayer[] =>
      [...host.querySelectorAll<HTMLElement>(".dz-layer")].map((el) => ({ el, k: Number(el.dataset.k) || 1 }));
    const still = reducedMotion();
    const cam = new DistrictCamera(host, layers, {
      inertia: !still,
      onTap: (t) => act.current(t?.closest<HTMLElement>(".dz-hit")?.dataset.spot ?? null),
      onEdge: (dir) => {
        const to = neighbourOf(district, dir);
        return !!to && districtNav.go(district, to, navigate);
      },
      onPull: (st) => hintsRef.current?.update(st),
    });
    camRef.current = cam;
    cam.setRange(panRange(window.innerWidth, window.innerHeight));
    const came = districtNav.takeArrival();
    const rest = restX(district, window.innerWidth, window.innerHeight); // места рекламы не режутся краем экрана
    if (came) cam.arrive(came.dir, still ? 0 : ARRIVE_MS, rest);
    else cam.jump(lastX.current ?? rest); // смена фазы суток подменяет рисунок — камера остаётся на месте
    if (import.meta.env.DEV) (window as unknown as { __districtCam?: DistrictCamera }).__districtCam = cam;
    return () => {
      lastX.current = cam.x;
      cam.destroy();
      camRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urls]);
  useLayoutEffect(() => {
    camRef.current?.setRange(panRange(vw, vh));
  }, [vw, vh]);

  // жизнь улицы — разовые события; не на слабых устройствах и не при «меньше движения».
  // Прохожий «Неон-рядов» — в dz-front (поверх прилавка, скорость улицы). Остальные спрайты остаются в улице.
  useEffect(() => {
    const mid = midRef.current;
    const front = frontRef.current;
    if (!mid || !urls || lite || !motionAllowed() || !LANES[district].length) return;
    if (district === "rows" && !front) return;
    const life = front
      ? startDistrictLife(mid, LANES[district], { front: { el: front, kinds: ["walker"] } })
      : startDistrictLife(mid, LANES[district]);
    if (import.meta.env.DEV) (window as unknown as { __districtSpawn?: unknown }).__districtSpawn = life.spawn;
    return life.stop;
  }, [urls, lite, district]);

  // показы — раз в сутки на объявление (сервер дедупит, клиент не повторяет), когда улица уже на экране
  useEffect(() => {
    if (!urls || !ads) return;
    for (const s of live) sendCityAdEvent(s.ad!.id, "impression", ads.day);
  }, [urls, ads, live]);

  // ссылка на место (?spot=): один раз — подъехать, если место за экраном, и открыть карточку объявления в эфире
  const focused = useRef(false);
  const focusTimer = useRef(0);
  useEffect(() => () => window.clearTimeout(focusTimer.current), []);
  useEffect(() => {
    const cam = camRef.current;
    if (!focus || focused.current || !urls || !ads || !cam) return;
    focused.current = true;
    const s = SURFACES[district]?.find((v) => v.spot === focus);
    if (!s) return;
    const w = window.innerWidth;
    const street = streetWidth(w, window.innerHeight);
    const off = !surfaceOnScreen(s, cam.x, street, w);
    const dur = off && !lite && motionAllowed() ? FOCUS_PAN_MS : 0;
    if (off) cam.panTo(cameraXFor(s, street, panRange(w, window.innerHeight)), dur);
    const open = () => live.some((x) => x.key === focus) && setPicked(focus);
    if (dur) focusTimer.current = window.setTimeout(open, dur);
    else open();
  }, [focus, urls, ads, live, district, lite]);

  // открыта карточка объявления или входа: «Назад» закрывает её, полоска районов прячется (как в «Прогулке» Центра)
  useEffect(() => {
    if (!pickedSpot && !entry) return;
    const root = document.documentElement;
    root.classList.add("city-walk-card");
    const off = pushBack(() => {
      setPicked(null);
      setEntry(false);
    });
    return () => {
      off();
      root.classList.remove("city-walk-card");
    };
  }, [pickedSpot, entry]);

  const sw = streetWidth(vw, vh);
  const layers = lite ? [{ id: "flat" as const, k: 1 }] : layersFor(district);
  return (
    <div
      ref={hostRef}
      className={`dz${lite ? " dz-lite" : ""}${urls ? " ready" : ""}`}
      data-district={district}
      aria-label={t("city.districtAria", { district: DISTRICT_RU[district] })}
      data-art={look.art}
      data-tint={look.tint ?? undefined}
      style={{ ["--dz-street" as string]: `${sw}px` } as CSSProperties}
    >
      {urls &&
        layers.map(({ id, k }) => {
          const w = layerBoxWidth(k, vw, vh);
          return (
            <div
              key={id}
              ref={id === "mid" ? midRef : undefined}
              className={`dz-layer dz-${id}`}
              data-k={k}
              style={{ width: w, marginLeft: -w / 2 }}
            >
              <img src={urls[id]} alt="" draggable={false} />
              {(id === "mid" || id === "flat") && (
                <DistrictIdleAds
                  district={district}
                  still={lite || !motionAllowed()}
                  picked={pickedSpot?.key ?? null}
                  onAct={(k) => act.current(k)}
                  poster={poster}
                />
              )}
              {(id === "mid" || id === "flat") && district !== "arena" && (
                <SecretSignal place={district} active={!!urls} still={lite || !motionAllowed()} />
              )}
            </div>
          );
        })}
      {urls && district === "rows" && !lite && (
        <div
          ref={frontRef}
          className="dz-layer dz-front"
          data-k={1}
          aria-hidden="true"
          style={{ width: sw, marginLeft: -sw / 2 }}
        />
      )}
      {look.tint && <div className={`dz-tint ${look.tint}`} aria-hidden="true" />}
      <div className="dz-ui">
        <div className="walk-top">
          <button
            type="button"
            className="walk-exit"
            onClick={() => {
              haptic.tap();
              exit();
            }}
          >
            <i aria-hidden="true">×</i>{" "}{t("walk.exit")}</button>
        </div>
        {failed || !urls || !isFinalArt(district) ? (
          <p className="dz-badge" role="status">
            {failed ? t("city.loadFail") : urls ? t("city.draft") : t("ui.loadingDots")}
          </p>
        ) : null}
        <EdgeHints ref={hintsRef} current={district} />
        <DistrictStrip current={district} onGo={go} />
        {pickedSpot && ads && <AdCard key={pickedSpot.key} spot={pickedSpot} day={ads.day} onClose={() => setPicked(null)} />}
        {entry && poster && <ArenaEntrySheet model={poster} onClose={() => setEntry(false)} />}
      </div>
    </div>
  );
}
