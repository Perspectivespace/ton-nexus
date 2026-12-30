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
});
