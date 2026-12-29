import { describe, expect, it } from "vitest";

/* CSS читаем с диска: в vitest импорт «?raw» для .css отдаёт пустую строку. */
type Fs = { readFileSync(path: URL, enc: "utf8"): string };
const fs = (globalThis as unknown as { process: { getBuiltinModule(id: string): Fs } }).process.getBuiltinModule("node:fs");
const read = (rel: string) => fs.readFileSync(new URL(rel, import.meta.url), "utf8");
const components = read("./components.css").replace(/\/\*[\s\S]*?\*\//g, "");
const index = read("./index.css").replace(/\/\*[\s\S]*?\*\//g, "");
const layout = read("../components/Layout.tsx");
const owner = read("../pages/Owner.tsx");
const shell = read("../components/owner/OwnerShell.tsx");

describe("кабинет владельца: ничего шире вьюпорта на 360 и 390", () => {
  it("сцена приложения не шире экрана и не раздувается содержимым", () => {
    expect(index).toMatch(/\.app-stage\s*\{[^}]*min-width:\s*0/);
    expect(index).toMatch(/\.app-stage\s*\{[^}]*max-width:\s*100%/);
    expect(index).toMatch(/\.app-stage\s*\{[^}]*overflow-x:\s*clip/);
    expect(layout).toContain("min-w-0 max-w-lg");
    expect(shell).toContain("min-w-0 max-w-full");
  });

  it("вкладки статусов заданий скроллятся внутри ряда, без вылезания страницы", () => {
    expect(components).toMatch(/\.ui-segline\s*\{[^}]*overflow-x:\s*auto/);
    expect(components).toMatch(/\.ui-segline\s*\{[^}]*min-width:\s*0/);
    expect(components).toMatch(/\.ui-segline\s*\{[^}]*max-width:\s*100%/);
    expect(components).toMatch(/\.ui-segline button\s*\{[^}]*min-height:\s*44px/);
    expect(owner).toContain("ow-task-filters");
    expect(components).toMatch(/\.ow-task-filters/);
  });

  it("карточки списка сжимаются и переносят длинные названия", () => {
    expect(components).toMatch(/\.ui-list\s*\{[^}]*min-width:\s*0/);
    expect(components).toMatch(/\.ui-row\s*\{[^}]*min-width:\s*0/);
    expect(components).toMatch(/\.ui-row \.ttl\s*\{[^}]*overflow-wrap:\s*anywhere/);
    expect(components).toMatch(/\.ui-cut\s*\{[^}]*min-width:\s*0/);
    expect(components).toMatch(/\.ui-lift\s*\{[^}]*max-width:\s*100%/);
  });

  it("вкладки кабинета на узком экране остаются тач-целью 44 px", () => {
    expect(components).toMatch(/@media \(max-width: 420px\)[\s\S]*?\.ow-tabs \.ui-tab \{[^}]*height:\s*44px/);
  });
});
