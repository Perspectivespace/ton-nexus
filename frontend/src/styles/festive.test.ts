import { describe, expect, it } from "vitest";

type Fs = { readFileSync(path: URL, enc: "utf8"): string };
const fs = (globalThis as unknown as { process: { getBuiltinModule(id: string): Fs } }).process.getBuiltinModule("node:fs");
const css = fs.readFileSync(new URL("./festive.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

describe("festive styles", () => {
  it("без backdrop-filter и без filter: blur", () => {
    expect(css).not.toMatch(/backdrop-filter/);
    expect(css).not.toMatch(/\bfilter\s*:/);
  });

  it("снег двигается только transform, на low-end и reduced-motion скрыт", () => {
    expect(css).toMatch(/@keyframes fest-snow-fall[\s\S]*transform:/);
    expect(css).toContain("html.low-end .fest-snow { display: none; }");
    expect(css).toMatch(/prefers-reduced-motion[\s\S]*\.fest-snow \{ display: none; \}/);
    expect(css).toContain("pointer-events: none");
  });

  it("крестик плашки не меньше 44 px", () => {
    expect(css).toMatch(/\.fest-greet-x \{[\s\S]*width: 44px;[\s\S]*height: 44px;/);
  });

  it("гирлянда: полоса ~36 px, касания не ловит, без box-shadow", () => {
    expect(css).toMatch(/\.fest-garland \{[\s\S]*height: 36px;[\s\S]*pointer-events: none;/);
    expect(css).not.toMatch(/\.fest-garland[\s\S]{0,400}box-shadow/);
    expect(css).not.toMatch(/\.fest-breathe[\s\S]{0,200}box-shadow/);
  });

  it("мерцание гирлянды — только opacity, 3 группы, на low-end и reduced-motion выкл", () => {
    const breathe = css.match(/@keyframes fest-breathe \{[\s\S]*?\n\}/)?.[0] ?? "";
    expect(breathe).toMatch(/opacity:/);
    expect(breathe).not.toMatch(/transform:/);
    expect(css).toContain(".fest-g1 { animation-delay: -1.2s; }");
    expect(css).toContain(".fest-g2 { animation-delay: -2.4s; }");
    expect(css).toContain("html.low-end .fest-breathe { animation: none; opacity: 1; }");
    expect(css).toMatch(/prefers-reduced-motion[\s\S]*\.fest-breathe \{ animation: none; opacity: 1; \}/);
  });
});
