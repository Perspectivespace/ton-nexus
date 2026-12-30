import { useEffect, useRef, useState } from "react";

/** Циан, золото, рубин, изумруд: почти белый центр → насыщенный цвет → чуть темнее край. */
const PALETTE = [
  { hot: "#F4FEFF", core: "#7AFCFF", mid: "#2BF5FF", deep: "#067A88", halo: "#2BF5FF", spot: "#5AF7FF" },
  { hot: "#FFF8EC", core: "#FFE08A", mid: "#FFC14A", deep: "#B86A08", halo: "#FFB547", spot: "#FFD27A" },
  { hot: "#FFF0F3", core: "#FF8AA3", mid: "#FF3D6A", deep: "#A01038", halo: "#FF3D6A", spot: "#FF6B8A" },
  { hot: "#F0FFF7", core: "#7DFFC0", mid: "#2EE89A", deep: "#0C7A4C", halo: "#2EE89A", spot: "#6DFFB8" },
] as const;

const H = 36;
const TOP = 2.4;
const SAG = 8.6;

/** ~10 ламп на 360 px, ~11 на 390. */
export function festiveLampCount(width: number) {
  return Math.max(8, Math.min(14, Math.round(width / 36)));
}

function LampGlass({ i }: { i: number }) {
  const p = PALETTE[i % PALETTE.length];
  return (
    <g>
      <rect x="-2.55" y="-0.15" width="5.1" height="3.5" rx=".55" fill="url(#festCap)" />
      <rect x="-2.55" y="2.55" width="5.1" height=".7" fill="#1A1E28" opacity=".62" />
      <rect x="-1.7" y=".35" width="1.15" height="2.3" rx=".3" fill="#F4F7FC" opacity=".38" />
      <path
        d="M0 3.15C5.35 3.15 6.15 8.55 5.35 13.55 4.65 17.55-4.65 17.55-5.35 13.55-6.15 8.55-5.35 3.15 0 3.15Z"
        fill={`url(#festLamp${i % PALETTE.length})`}
        stroke={p.deep}
        strokeWidth=".55"
        strokeOpacity=".55"
      />
      <ellipse cx="-1.55" cy="8.4" rx="1.35" ry="2.7" fill="#fff" opacity=".55" />
      <ellipse cx="1.15" cy="13.4" rx=".7" ry="1.15" fill="#fff" opacity=".2" />
    </g>
  );
}

function LampGlow({ i }: { i: number }) {
  return (
    <g>
      <ellipse cx="0" cy="11.2" rx="13.4" ry="15.2" fill={`url(#festHalo${i % PALETTE.length})`} />
      <ellipse cx="0" cy="10.4" rx="2.15" ry="3.05" fill={`url(#festHot${i % PALETTE.length})`} />
    </g>
  );
}

/** Гирлянда под шапкой: провод с провисаниями, металлические патроны, горящие лампы. Касания не ловит. */
export function FestiveGarland() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(360);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const sync = () => setWidth(Math.max(240, Math.round(el.clientWidth || 360)));
    sync();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", sync);
      return () => window.removeEventListener("resize", sync);
    }
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const n = festiveLampCount(width);
  const step = width / n;
  let wire = `M 0 ${TOP}`;
  const lamps: { x: number; y: number; i: number }[] = [];
  for (let i = 0; i < n; i++) {
    const x0 = i * step;
    const x1 = (i + 1) * step;
    const mid = (x0 + x1) / 2;
    wire += ` Q ${mid} ${TOP + SAG} ${x1} ${TOP}`;
    lamps.push({ x: mid, y: TOP + SAG - 0.35, i });
  }

  return (
    <div ref={ref} className="fest-garland" aria-hidden>
      <svg viewBox={`0 0 ${width} ${H}`} width="100%" height={H} overflow="visible">
        <defs>
          {PALETTE.map((p, i) => (
            <radialGradient key={`lamp-${p.mid}`} id={`festLamp${i}`} cx=".34" cy=".28" r=".82">
              <stop offset="0" stopColor={p.hot} />
              <stop offset=".16" stopColor={p.core} />
              <stop offset=".48" stopColor={p.mid} />
              <stop offset="1" stopColor={p.deep} />
            </radialGradient>
          ))}
          {PALETTE.map((p, i) => (
            <radialGradient key={`hot-${p.mid}`} id={`festHot${i}`} cx=".5" cy=".45" r=".55">
              <stop offset="0" stopColor="#FFFFFF" stopOpacity=".98" />
              <stop offset=".45" stopColor={p.core} stopOpacity=".85" />
              <stop offset="1" stopColor={p.mid} stopOpacity="0" />
            </radialGradient>
          ))}
          {PALETTE.map((p, i) => (
            <radialGradient key={`halo-${p.mid}`} id={`festHalo${i}`} cx=".5" cy=".48" r=".5">
              <stop offset="0" stopColor={p.halo} stopOpacity=".62" />
              <stop offset=".38" stopColor={p.halo} stopOpacity=".28" />
              <stop offset=".72" stopColor={p.halo} stopOpacity=".08" />
              <stop offset="1" stopColor={p.halo} stopOpacity="0" />
            </radialGradient>
          ))}
          {PALETTE.map((p, i) => (
            <radialGradient key={`spot-${p.mid}`} id={`festSpot${i}`} cx=".5" cy=".35" r=".7">
              <stop offset="0" stopColor={p.spot} stopOpacity=".42" />
              <stop offset=".55" stopColor={p.spot} stopOpacity=".14" />
              <stop offset="1" stopColor={p.spot} stopOpacity="0" />
            </radialGradient>
          ))}
          <linearGradient id="festCap" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#F2F5FA" />
            <stop offset=".28" stopColor="#B7C0CE" />
            <stop offset=".62" stopColor="#6A7384" />
            <stop offset="1" stopColor="#2C3340" />
          </linearGradient>
          <linearGradient id="festWireHi" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#4A5364" />
            <stop offset="1" stopColor="#141820" />
          </linearGradient>
        </defs>
        {lamps.map(({ x, y, i }) => (
          <g key={`spot-${i}`} transform={`translate(${x} ${y})`}>
            <ellipse cx="0" cy="22.6" rx="9.2" ry="4.4" fill={`url(#festSpot${i % PALETTE.length})`} />
          </g>
        ))}
        {[0, 1, 2].map((g) => (
          <g key={`glow-${g}`} className={`fest-breathe fest-g${g}`}>
            {lamps
              .filter(({ i }) => i % 3 === g)
              .map(({ x, y, i }) => (
                <g key={`glow-${i}`} transform={`translate(${x} ${y})`}>
                  <LampGlow i={i} />
                </g>
              ))}
          </g>
        ))}
        <path d={wire} fill="none" stroke="#0B0D12" strokeWidth="1.85" strokeLinecap="round" />
        <path d={wire} fill="none" stroke="url(#festWireHi)" strokeWidth=".85" strokeLinecap="round" opacity=".9" />
        {lamps.map(({ x, y, i }) => (
          <g key={`glass-${i}`} transform={`translate(${x} ${y})`}>
            <LampGlass i={i} />
          </g>
        ))}
      </svg>
    </div>
  );
}
