import { useEffect, useRef, useState } from "react";

const PALETTE = [
  { core: "#7EC8D4", mid: "#2F7F8C", deep: "#1A4E58", glow: "rgba(90,170,184,.38)" },
  { core: "#E2C48A", mid: "#B08948", deep: "#6E5428", glow: "rgba(196,154,82,.36)" },
  { core: "#D0808C", mid: "#9A3E4C", deep: "#5C2430", glow: "rgba(168,78,90,.34)" },
  { core: "#7CB89A", mid: "#3D7A60", deep: "#234838", glow: "rgba(78,140,112,.34)" },
] as const;

function lampCount(width: number) {
  return Math.max(8, Math.min(16, Math.round(width / 34)));
}

/** Гирлянда под шапкой: тёмный провод с провисаниями и стеклянные капли. Статика, касания не ловит. */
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

  const n = lampCount(width);
  const h = 22;
  const top = 3.2;
  const sag = 6.4;
  const step = width / n;
  let wire = `M 0 ${top}`;
  const lamps: { x: number; y: number; i: number }[] = [];
  for (let i = 0; i < n; i++) {
    const x0 = i * step;
    const x1 = (i + 1) * step;
    const mid = (x0 + x1) / 2;
    wire += ` Q ${mid} ${top + sag} ${x1} ${top}`;
    lamps.push({ x: mid, y: top + sag - 0.4, i });
  }

  return (
    <div ref={ref} className="fest-garland" aria-hidden>
      <svg viewBox={`0 0 ${width} ${h}`} width="100%" height={h}>
        <defs>
          {PALETTE.map((p, i) => (
            <radialGradient key={p.core} id={`festLamp${i}`} cx=".32" cy=".28" r=".78">
              <stop offset="0" stopColor={p.core} />
              <stop offset=".42" stopColor={p.mid} />
              <stop offset="1" stopColor={p.deep} />
            </radialGradient>
          ))}
          <linearGradient id="festCap" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#E8EDF4" />
            <stop offset=".45" stopColor="#8B93A4" />
            <stop offset="1" stopColor="#3A4150" />
          </linearGradient>
          <linearGradient id="festWireHi" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#3A4152" />
            <stop offset="1" stopColor="#12151C" />
          </linearGradient>
        </defs>
        <path d={wire} fill="none" stroke="#0B0D12" strokeWidth="1.55" strokeLinecap="round" />
        <path d={wire} fill="none" stroke="url(#festWireHi)" strokeWidth=".7" strokeLinecap="round" opacity=".85" />
        {lamps.map(({ x, y, i }) => {
          const p = PALETTE[i % PALETTE.length];
          return (
            <g key={i} transform={`translate(${x} ${y})`}>
              <ellipse cx="0" cy="7.2" rx="6.4" ry="7.6" fill={p.glow} />
              <rect x="-1.7" y="-0.2" width="3.4" height="2.3" rx=".45" fill="url(#festCap)" />
              <rect x="-1.7" y="1.5" width="3.4" height=".45" fill="#1A1E28" opacity=".55" />
              <path
                d="M0 1.9C2.55 1.9 3.35 5.1 2.7 7.7 2.15 10.05-2.15 10.05-2.7 7.7-3.35 5.1-2.55 1.9 0 1.9Z"
                fill={`url(#festLamp${i % PALETTE.length})`}
              />
              <ellipse cx="-0.85" cy="5.3" rx=".85" ry="1.7" fill="#fff" opacity=".42" />
              <ellipse cx=".7" cy="7.6" rx=".45" ry=".7" fill="#fff" opacity=".16" />
            </g>
          );
        })}
      </svg>
    </div>
  );
}
