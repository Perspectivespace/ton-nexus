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
import { CALC_PATH } from "@/lib/ownerGuideContent";
import defaults from "@/lib/ownerGuideDefaults.fixture.json";
import { GUIDE_SHOTS } from "@/lib/ownerGuideShots";
import { OwnerGuideView } from "./OwnerGuide";

const facts: GuideFacts = {
  deposit: { enabled: false, min_ton: "0.1" },
  payout: { enabled: false },
  withdraw: {
    min_ton: "0.2", max_per_request_ton: "50", daily_per_user_ton: "20", cooldown_hours: 24,
    linked_wallet_only: true, review_threshold_ton: "10", mode: "manual", alerts_enabled: true, alert_threshold_ton: "10",
  },
  miner: { ton_per_hour: "0.00013889" },
  daily: Object.fromEntries([1, 2, 3, 4, 5, 6, 7].map((d) => [`day_${d}`, { ton: "0.001", xp: 1, focus: 0 }])),
};

function markup(node: ReactNode) {
  return renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>);
}
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("экран «Гид владельца»", () => {
  it("игроку показывает «Нет доступа»", () => {
    const t = text(markup(<OwnerGuideView allowed={false} loading={false} />));
    expect(t).toContain("Гид доступен только владельцу и админам.");
    expect(t).not.toContain("Оглавление");
  });

  it("оглавление: все главы открываются, пометок «скоро» нет", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={facts} />));
    expect(t).toContain("Гид владельца");
    for (const s of ["С чего начать", "Вывод: минимум и лимиты", "Майнер", "Усиление майнера", "Награды игрокам", "Кошельки TON", "Деньги проекта", "Касса"]) expect(t).toContain(s);
    expect(t).not.toMatch(/(^|\s)скоро(\s|$|·)/);
  });

  it("глава «Майнер»: описание настройки и текущее значение", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={{ ...facts, settings: defaults.settings }} initialOpen="miner" />));
    for (const s of ["Скорость добычи", "Кабинет → Экономика → Майнер", "Сейчас", "0,00013889 TON/ч", "Что делает.", "Если поднять.", "Если опустить.", "Прибавка за Мощность", "30%"]) expect(t).toContain(s);
  });

  it("глава «Награды игрокам»: реферальная награда с суммой и целевым уровнем", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={{ ...facts, settings: defaults.settings }} initialOpen="rewards" />));
    expect(t).toContain("Реферальная награда");
    expect(t).toContain("0,05 TON");
    expect(t).toContain("Целевой уровень");
    expect(t).not.toContain("Начисление за приглашённых друзей ещё не подключено");
  });

  it("настройки не загрузились: в карточках «…»", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} factsFailed initialOpen="upgrade" />));
    expect(t).toContain("Цена попытки усиления");
    expect(t).toContain("…");
  });

  it("глава «Касса»: текущие лимиты и пометки «пока не работает»", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={facts} initialOpen="kassa" />));
    expect(t).toContain("Заявки от 10 TON помечены");
    expect(t).toContain("Больше всего за одну заявку 20 TON");
    expect(t).toContain("Пауза между заявками 24 ч");
    expect(t).toContain("пока не работает");
    expect(t).toContain("Режим «Автоматически» пока не работает");
    expect(t).toContain("закрытый Telegram-чат");
    expect(t).toContain("SUPPORT_CHAT_ID");
    expect(t).not.toContain("пока не работают");
    expect(t).not.toContain("закрытого чата для оповещений ещё нет");
    expect(t).not.toContain("вывод … TON");
  });

  it("глава «Лимиты вывода»: оповещения описаны, автовыплата помечена", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={{ ...facts, settings: defaults.settings }} initialOpen="limits" />));
    expect(t).toContain("Оповещения владельцу");
    expect(t).toContain("закрытый Telegram-чат");
    expect(t).toContain("SUPPORT_CHAT_ID");
    expect(t).toContain("пока не работает");
    expect(t).toContain("Автоматически");
    expect(t).not.toContain("пока не работают");
    expect(t).not.toContain("оповещений ещё нет");
  });

  it("глава «Деньги проекта»: ссылка на калькулятор и цифры майнера", () => {
    const html = markup(<OwnerGuideView allowed loading={false} facts={facts} initialOpen="money" />);
    expect(html).toContain(`href="${CALC_PATH}"`);
    expect(html).not.toContain("target=\"_blank\"");
    expect(html).not.toContain("cursor.com/canvas");
    const t = text(html);
    expect(t).toContain("скорость 0,00013889 TON в час");
    expect(t).toContain("около 0,1 TON за 30 дней");
  });

  it("настройки не загрузились: «…» и предупреждение", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} factsFailed initialOpen="kassa" />));
    expect(t).toContain("Настройки сейчас не загрузились");
    expect(t).toContain("Минимальный вывод … TON");
  });

  it("целевая карточка получает стабильный id и класс подсветки", () => {
    const html = markup(
      <OwnerGuideView
        allowed
        loading={false}
        facts={{ ...facts, settings: defaults.settings }}
        initialOpen="miner"
        highlightedCard="miner_base_rate"
        back="/owner?tab=economy"
      />,
    );
    expect(html).toContain('id="card-miner_base_rate"');
    expect(html).toContain('class="og-set og-set-hit"');
  });

  it("кнопка «Пройти экскурсию заново» стоит в панели вступления", () => {
    const html = markup(<OwnerGuideView allowed loading={false} facts={facts} onReplayTour={() => {}} />);
    expect(html).toContain("Пройти экскурсию заново");
    expect(html).toContain("ui-btn ghost");
    const t = text(html);
    expect(t.indexOf("Пройти экскурсию заново")).toBeGreaterThan(t.indexOf("Цифры в тексте берутся"));
  });

  it("без обработчика повтора кнопки экскурсии нет", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={facts} />));
    expect(t).not.toContain("Пройти экскурсию заново");
  });

  it("встраивает статические WebP-скриншоты с размерами, lazy-loading и подписями без длинного тире", () => {
    const html = markup(<OwnerGuideView allowed loading={false} facts={{ ...facts, settings: defaults.settings }} />);
    const shots = Object.values(GUIDE_SHOTS);
    expect(shots.length).toBeGreaterThanOrEqual(8);
    expect(shots.length).toBeLessThanOrEqual(10);
    for (const s of shots) {
      expect(s.caption).not.toContain("—");
      expect(html).toContain(`data-shot="${s.id}"`);
      expect(html).toContain(`width="${s.w}"`);
      expect(html).toContain(`height="${s.h}"`);
      expect(html).toContain('loading="lazy"');
    }
  });
});
