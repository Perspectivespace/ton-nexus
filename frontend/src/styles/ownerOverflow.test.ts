import { describe, expect, it } from "vitest";

type Fs = { readFileSync(path: URL, enc: "utf8"): string };
const fs = (globalThis as unknown as { process: { getBuiltinModule(id: string): Fs } }).process.getBuiltinModule("node:fs");
const css = fs.readFileSync(new URL("./components.css", import.meta.url), "utf8");
const index = fs.readFileSync(new URL("./index.css", import.meta.url), "utf8");

describe("кабинет и линейные вкладки не шире экрана", () => {
  it("линейные вкладки прокручиваются внутри ряда", () => {
    expect(css).toMatch(/\.ui-segline \{[^}]*min-width:\s*0/);
    expect(css).toMatch(/\.ui-segline \{[^}]*max-width:\s*100%/);
    expect(css).toMatch(/\.ui-segline \{[^}]*overflow-x:\s*auto/);
  });

  it("фильтры заданий в кабинете переносятся, а не обрезаются", () => {
    expect(css).toContain(".ow-task-filters.ui-segline { flex-wrap: wrap; overflow-x: visible; gap: 4px 16px; }");
  });

  it("разделы кабинета всегда сетка из трёх колонок, без порога 420 px", () => {
    expect(css).toContain(".ow-tabs .ui-tabs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }");
    expect(css).not.toMatch(/@media \(max-width: 420px\) \{\s*\.ow-tabs/);
  });

  it("сцена приложения не растягивается содержимым", () => {
    expect(index).toMatch(/\.app-stage \{[^}]*min-width:\s*0/);
    expect(index).toMatch(/\.app-shell \{[^}]*overflow-x:\s*hidden/);
  });
});
