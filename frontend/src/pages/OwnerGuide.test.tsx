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
import { CALC_URL } from "@/lib/ownerGuideContent";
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

  it("оглавление: три главы и будущие с пометкой «скоро»", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={facts} />));
    expect(t).toContain("Гид владельца");
    for (const s of ["С чего начать", "Деньги проекта", "Касса", "Лимиты вывода", "Майнер и усиление", "скоро"]) expect(t).toContain(s);
  });

  it("глава «Касса»: текущие лимиты и пометки «пока не работает»", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} facts={facts} initialOpen="kassa" />));
    expect(t).toContain("Заявки от 10 TON помечены");
    expect(t).toContain("Больше всего за одну заявку 20 TON");
    expect(t).toContain("Пауза между заявками 24 ч");
    expect(t).toContain("пока не работает");
    expect(t).not.toContain("вывод … TON");
  });

  it("глава «Деньги проекта»: ссылка на калькулятор и цифры майнера", () => {
    const html = markup(<OwnerGuideView allowed loading={false} facts={facts} initialOpen="money" />);
    expect(html).toContain(`href="${CALC_URL}"`);
    const t = text(html);
    expect(t).toContain("скорость 0,00013889 TON в час");
    expect(t).toContain("около 0,1 TON за 30 дней");
  });

  it("настройки не загрузились: «…» и предупреждение", () => {
    const t = text(markup(<OwnerGuideView allowed loading={false} factsFailed initialOpen="kassa" />));
    expect(t).toContain("Настройки сейчас не загрузились");
    expect(t).toContain("Минимальный вывод … TON");
  });
});
