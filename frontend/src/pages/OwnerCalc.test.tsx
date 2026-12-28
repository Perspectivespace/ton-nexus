import { describe, expect, it, vi } from "vitest";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.window ??= globalThis;
  g.addEventListener ??= () => {};
  g.removeEventListener ??= () => {};
});

import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { GuideFacts } from "@/lib/ownerGuide";
import defaults from "@/lib/ownerGuideDefaults.fixture.json";
import { OwnerCalcView } from "./OwnerCalc";

const facts = defaults as unknown as GuideFacts;

function markup(node: ReactNode) {
  return renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);
}
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("экран «Калькулятор экономики»", () => {
  it("игроку и админу показывает «Нет доступа»", () => {
    const t = text(markup(<OwnerCalcView allowed={false} loading={false} />));
    expect(t).toContain("Нет доступа");
    expect(t).toContain("Калькулятор открыт только владельцу.");
    expect(t).not.toContain("Доход проекта");
  });

  it("владельцу показывает итоги, сценарий и кнопку сброса", () => {
    const html = markup(<OwnerCalcView allowed loading={false} facts={facts} />);
    const t = text(html);
    expect(t).toContain("Калькулятор экономики");
    expect(t).toContain("Песочница");
    expect(t).toContain("Доход проекта");
    expect(t).toContain("Выплаты игрокам");
    expect(t).toContain("Чистый итог");
    expect(t).toContain("Доход / выплаты");
    expect(t).toContain("За день");
    expect(t).toContain("За 30 дней");
    expect(t).toContain("Активных игроков в день");
    expect(t).toContain("Базовая ставка майнера");
    expect(t).toContain("Сбросить к текущим настройкам");
    expect(t).toContain("Комиссии заданий");
    expect(t).toContain("Попытки усиления");
    expect(html).not.toContain("backdrop-filter");
  });

  it("ошибку загрузки показывает только при упавшем запросе", () => {
    const t = text(markup(<OwnerCalcView allowed loading={false} factsFailed />));
    expect(t).toContain("Не удалось загрузить текущие настройки экономики");
    expect(t).not.toContain("0,00013889");
  });

  it("при успешном ответе без одного поля не падает и показывает предупреждение", () => {
    const partial = {
      ...facts,
      settings: { ...facts.settings, upgrade_base_cost: {} },
    };
    const html = markup(<OwnerCalcView allowed loading={false} facts={partial} />);
    const t = text(html);
    expect(t).not.toContain("Не удалось загрузить текущие настройки экономики");
    expect(t).toContain("Часть настроек не нашлась — подставлен 0, можно ввести вручную");
    expect(t).toContain("Средняя цена усиления");
    expect(t).toContain("Доход проекта");
    expect(t).toContain("Базовая ставка майнера");
  });
});
