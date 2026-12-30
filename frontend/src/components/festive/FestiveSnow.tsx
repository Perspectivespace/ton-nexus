import type { CSSProperties } from "react";
import { snowMotionAllowed } from "@/lib/festive";

/** 13 частиц разного размера и фазы падения. Слой один — бюджет главной ≤ 19. */
const FLAKES = [
  { s: 11, x: 6, o: 0.78, y: 4 },
  { s: 7, x: 14, o: 0.55, y: 18 },
  { s: 13, x: 23, o: 0.8, y: 9 },
  { s: 8, x: 31, o: 0.48, y: 28 },
  { s: 10, x: 42, o: 0.7, y: 2 },
  { s: 6.5, x: 51, o: 0.42, y: 22 },
  { s: 12, x: 58, o: 0.76, y: 12 },
  { s: 7.5, x: 67, o: 0.58, y: 33 },
  { s: 14, x: 74, o: 0.8, y: 7 },
  { s: 8.5, x: 81, o: 0.5, y: 25 },
  { s: 11, x: 88, o: 0.72, y: 15 },
  { s: 7, x: 93, o: 0.46, y: 30 },
  { s: 9.5, x: 38, o: 0.64, y: 20 },
] as const;

/**
 * Снег поверх фона. Одна бесконечная анимация слоя (бюджет главной ≤ 19).
 * На low-end и при «уменьшить движение» не рисуется.
 */
export function FestiveSnow() {
  if (!snowMotionAllowed()) return null;
  return (
    <div className="fest-snow" aria-hidden>
      <div className="fest-snow-fall">
        {[0, 1].map((copy) =>
          FLAKES.map((f, i) => (
            <i
              key={`${copy}-${i}`}
              className="fest-flake"
              style={
                {
                  "--s": `${f.s}px`,
                  "--x": `${f.x}%`,
                  "--o": String(f.o),
                  "--y": `${(copy === 0 ? 54 : 4) + f.y}%`,
                  "--dx": `${((i % 5) - 2) * 6}px`,
                } as CSSProperties
              }
            />
          )),
        )}
      </div>
    </div>
  );
}
