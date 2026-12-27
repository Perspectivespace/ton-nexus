import { describe, expect, it } from "vitest";

/* CSS и Layout читаем с диска: в vitest импорт «?raw» для .css отдаёт пустую строку. */
type Fs = { readFileSync(path: URL, enc: "utf8"): string };
const fs = (globalThis as unknown as { process: { getBuiltinModule(id: string): Fs } }).process.getBuiltinModule("node:fs");
const read = (rel: string) => fs.readFileSync(new URL(rel, import.meta.url), "utf8");
const components = read("./components.css");
const tokens = read("./tokens.css");
const layout = read("../components/Layout.tsx");

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
const lum = (c: [number, number, number]) => {
  const [r, g, b] = c.map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: [number, number, number], b: [number, number, number]) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};
const token = (block: string, name: string) => {
  const m = block.match(new RegExp(`${name}:\\s*(#[0-9A-Fa-f]{6})`));
  if (!m) throw new Error(`нет токена ${name}`);
  return hex(m[1]);
};

describe("док: подложка не накрывает последнюю строку", () => {
  it("лента с доком имеет нижний отступ не меньше 10.5rem", () => {
    expect(layout).toContain("pb-[calc(10.5rem+var(--safe-b,0px))]");
    expect(layout).not.toContain("pb-[calc(8rem+var(--safe-b,0px))]");
  });

  it("deep-подложка растворяется к фону темы без резкой полки .92", () => {
    const css = components.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).toMatch(/\.ui-dock\.deep::after\s*\{[^}]*color-mix\(in srgb, var\(--city-floor\)/);
    expect(css).toMatch(/\.ui-lift \+ \*/);
    expect(css).not.toMatch(/ui-dock\.deep::after[^}]*rgba\(238,\s*241,\s*246,\s*\.92\)/);
    expect(css).not.toMatch(/ui-dock\.deep::after[^}]*rgba\(5,\s*7,\s*12,\s*\.92\)/);
    expect(css).not.toMatch(/backdrop-filter/);
  });
});

describe("вторичные подписи: контраст ≥ 4.5:1 на фоне темы", () => {
  const dark = tokens.slice(tokens.indexOf(":root, [data-theme=\"dark\"]"), tokens.indexOf("[data-theme=\"light\"]"));
  const light = tokens.slice(tokens.indexOf("[data-theme=\"light\"]"), tokens.indexOf(":root {\n  --f-display"));

  it("text-2 и text-3 читаются на --bg в обеих темах", () => {
    expect(ratio(token(dark, "--text-2"), token(dark, "--bg"))).toBeGreaterThanOrEqual(4.5);
    expect(ratio(token(dark, "--text-3"), token(dark, "--bg"))).toBeGreaterThanOrEqual(4.5);
    expect(ratio(token(light, "--text-2"), token(light, "--bg"))).toBeGreaterThanOrEqual(4.5);
    expect(ratio(token(light, "--text-3"), token(light, "--bg"))).toBeGreaterThanOrEqual(4.5);
    // светлая щель 0.86 поверх тёмного города ≈ rgb(215,218,223): text-3 тоже должен читаться
    expect(ratio(token(light, "--text-3"), [215, 218, 223])).toBeGreaterThanOrEqual(4.5);
    expect(ratio(token(light, "--text-2"), [215, 218, 223])).toBeGreaterThanOrEqual(4.5);
  });
});
