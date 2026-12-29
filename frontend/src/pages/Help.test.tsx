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
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { HelpFacts } from "@/api/hooks";
import { DEFAULT_OPEN, Help, HelpView, SHOW_FAIR_PLAY, isAmbassadorRole } from "./Help";

const me = {
  id: 1, telegram_id: 1, username: "p", first_name: "Игрок", balance: "1", xp: 0, level: 3,
  focus_tokens: 0, block_tokens: 0, success_boost_bp: 0,
  is_ambassador: false, is_admin: false, is_owner: false, can_deploy: false,
};

const facts: HelpFacts = {
  deposit: { enabled: true, min_ton: "0.4", max_ton: "10000" },
  withdraw: { min_ton: "1.25", max_per_request_ton: "50", daily_per_user_ton: "20", cooldown_hours: 24, linked_wallet_only: true },
  ads: { min_level: 4, min_days: 2, max_days: 14, price_per_day: { line: "2", banner: "0.8", neon: "0.4", facade_screen: "3" } },
  arena: { commission_bp: 500, commission_percent: "5", stake_ton: "0.2", fill_timeout_s: 180 },
  visit: { reward_ton: "0.02", commission_bp: 2500, commission_percent: "25" },
  miner: {
    base_rate_ton_per_hour: "0.0002",
    caps: { power: 8, capacity: 9, acceleration: 11, luck: 12, stability: 13 },
    level_max: 53,
    boost_base_ton: "0.07",
    boost_step_ton: "0.03",
    boost_chance_percent: "60",
  },
  daily: {
    days: ["0.001", "0.002", "0.003", "0.004", "0.005", "0.006", "0.007"],
    min_ton: "0.001",
    max_ton: "0.007",
    week_total_ton: "0.028",
  },
  referral: { reward_ton: "0.08", target_level: 4 },
};

function markup(node: ReactNode, seed: Record<string, unknown> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  for (const [k, v] of Object.entries(seed)) qc.setQueryData(k.split("/"), v);
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\u2060/g, "").replace(/\s+/g, " ");
const render = (node: ReactNode, seed: Record<string, unknown>) => text(markup(node, seed));

describe("Помощь", () => {
  it("блок честности выключен, пока нет штрафа", () => {
    expect(SHOW_FAIR_PLAY).toBe(false);
    const t = render(<Help />, { help: facts, me });
    expect(t).not.toContain("Честное выполнение");
    expect(t).not.toContain("Fair play");
  });

  it("числа приходят из сводки, амбассадору раздел виден только его роли", () => {
    const player = render(<Help />, { help: facts, me });
    expect(player).toContain("0.4");
    expect(player).toContain("1.25");
    expect(player).toContain("0.2");
    expect(player).toContain("3 минуты");
    expect(player).toContain("5%");
    expect(player).toContain("0.02");
    expect(player).toContain("25%");
    expect(player).not.toContain("Амбассадору");
    expect(isAmbassadorRole({ is_ambassador: true, is_admin: true, is_owner: false })).toBe(false);

    const amb = render(<Help />, { help: facts, me: { ...me, is_ambassador: true } });
    expect(amb).toContain("Амбассадору");
    expect(amb).toContain("Управление");
  });

  it("лимиты вывода из сводки; только привязанный кошелёк", () => {
    const t = render(<Help />, { help: facts, me });
    expect(t).toContain("За заявку до 50 TON");
    expect(t).toContain("В сутки до (МСК) 20 TON");
    expect(t).toContain("Между заявками 24 ч");
    expect(t).toContain("вывод уходит только на него");
    expect(t).not.toContain("укажешь в форме");
  });

  it("лимит 0 — строки нет; любой адрес — другой шаг", () => {
    const w = { min_ton: "1.25", max_per_request_ton: "0", daily_per_user_ton: "0", cooldown_hours: 0, linked_wallet_only: false };
    const t = render(<Help />, { help: { ...facts, withdraw: w }, me });
    expect(t).not.toContain("За заявку до");
    expect(t).not.toContain("В сутки до");
    expect(t).not.toContain("Между заявками");
    expect(t).toContain("укажешь в форме");
    expect(t).not.toContain("только на него");
  });

  it("старый сервер без лимитов — строк нет, шаг про привязанный кошелёк", () => {
    const t = render(<Help />, { help: { ...facts, withdraw: { min_ton: "1.25" } }, me });
    expect(t).not.toContain("За заявку до");
    expect(t).toContain("только на него");
  });

  it("пополнение закрыто — без инструкции с суммами", () => {
    const t = render(<Help />, { help: { ...facts, deposit: { ...facts.deposit, enabled: false } }, me });
    expect(t).toContain("Пополнение сейчас закрыто");
    expect(t).not.toContain("10000");
    expect(t).not.toContain("Максимум за раз");
    expect(t).not.toContain("комментарий");
  });

  it("сводка не пришла — нет запасных чисел и плиток", () => {
    const html = text(markup(<HelpView status="error" ambassador={false} lang="ru" />));
    expect(html).toContain("не загрузились");
    expect(html).not.toContain("Главное в цифрах");
    expect(html).not.toContain("0.2");
    expect(html).not.toContain("0.01");
    expect(html).not.toContain("0.00013889");
    expect(html).not.toContain("0.0002");
    expect(html).not.toContain("{");
    expect(html).not.toContain("Минимум");
    expect(html).not.toMatch(/\d\s*TON/);
    expect(html).not.toMatch(/\d\s*%/);
    expect(html).toContain("Майнер копит TON");
    expect(html).toContain("Пожаловаться");
    // разделы без чисел на месте
    expect(html).toContain("Баланс живёт в приложении");
    expect(html).toContain("Правила и выплаты");
  });

  it("пока сводка грузится — тоже без чисел", () => {
    const html = text(markup(<HelpView status="loading" ambassador={false} lang="ru" />));
    expect(html).not.toContain("Главное в цифрах");
    expect(html).not.toContain("Минимум");
    expect(html).not.toContain("не загрузились");
  });

  it("плитки сверху — живые числа из сводки", () => {
    const html = markup(<HelpView status="ready" facts={facts} ambassador={false} lang="ru" />);
    const tiles = text(html.slice(html.indexOf("hp-facts"), html.indexOf("hp-accs")));
    expect(tiles).toContain("Вывод от");
    expect(tiles).toContain("1.25");
    expect(tiles).toContain("Ставка арены");
    expect(tiles).toContain("0.2");
    expect(tiles).toContain("Комиссия арены");
    expect(tiles).toContain("5");
    expect(tiles).toContain("Реклама с уровня");
    expect(tiles).toContain("2–14 суток");
    // пополнения среди плиток нет: оно может быть закрыто
    expect(tiles).not.toContain("0.4");
  });

  it("разделы: открыт «Баланс», остальные свёрнуты; шапка и кнопка в «Поддержку»", () => {
    expect(DEFAULT_OPEN).toBe("balance");
    const html = markup(<HelpView status="ready" facts={facts} ambassador={false} lang="ru" />);
    const expanded = [...html.matchAll(/aria-expanded="(true|false)"/g)].map((m) => m[1]);
    expect(expanded).toEqual(["true", "false", "false", "false", "false", "false", "false", "false", "false"]);
    expect((html.match(/role="region"[^>]*hidden=""/g) ?? []).length).toBe(8);
    expect(html).toContain('href="/support"');
    expect(html).toContain('href="/wallet"');
    expect(text(html)).toContain("Не нашёл ответ");
    expect(text(html)).not.toContain("Суммы на экране");
    expect(html).not.toContain('class="ui-sec"');
  });

  it("тексты разделов на месте целиком: шаги и строки, а не абзацы", () => {
    const t = render(<Help />, { help: facts, me });
    for (const s of [
      "В переводе укажи свой комментарий",
      "обычно за 5–30 секунд",
      "вручную, обычно в течение 24 часов",
      "Пока одна заявка открыта, вторую не создать.",
      "До старта можно выйти и забрать ставку.",
      "5% банка",
      "Партнёрская услуга",
      "удаляется через 24 часа после проверки",
      "только тот, кто проверяет",
      "с 4-го уровня",
      "от 2 до 14 суток",
      "сутки считаются по Москве",
      "Экран на фасаде чаши Арены не продаётся",
      "ежедневная отметка",
      "Комиссию он не уменьшает.",
      "Это не твой уровень.",
      "Neon Nexus открывается внутри Telegram.",
      "«Обновить» на этом экране не сбрасывает матч.",
      "Майнер и награды",
      "Пожаловаться",
      "Пригласить друзей",
      "Ссылка и код — в Профиле",
    ]) expect(t).toContain(s);
  });

  it("приглашения — живые цифры из сводки; 0 скрывает сумму", () => {
    const t = render(<Help />, { help: facts, me });
    expect(t).toContain("0.08");
    expect(t).toContain("4 ур.");
    expect(t).toContain("Награда приходит один раз");
    const off = render(<Help />, { help: { ...facts, referral: { reward_ton: "0", target_level: 4 } }, me });
    expect(off).toContain("Награда сейчас выключена");
    expect(off).not.toContain("0.08");
    const { referral: _r, ...old } = facts;
    const stale = render(<Help />, { help: old, me });
    expect(stale).toContain("Пригласить друзей");
    expect(stale).not.toContain("Награда за друга");
    expect(stale).not.toContain("0.05");
  });

  it("майнер и ежедневка — живые числа из сводки", () => {
    const t = render(<Help />, { help: facts, me });
    expect(t).toContain("0.0002");
    expect(t).toContain("TON/ч");
    expect(t).toContain("8 ур.");
    expect(t).toContain("53 ур.");
    expect(t).toContain("0.07");
    expect(t).toContain("0.03");
    expect(t).toContain("60%");
    expect(t).toContain("День 1");
    expect(t).toContain("0.001");
    expect(t).toContain("День 7");
    expect(t).toContain("0.007");
    expect(t).toContain("0.028");
    expect(t).not.toContain("0.00013889");
  });

  it("старый сервер без miner/daily — без запасных цифр майнера", () => {
    const { miner: _m, daily: _d, ...old } = facts;
    const t = render(<Help />, { help: old, me });
    expect(t).toContain("Майнер копит TON");
    expect(t).not.toContain("0.00013889");
    expect(t).not.toContain("0.0002");
    expect(t).not.toContain("Базовая добыча");
    expect(t).not.toContain("За неделю");
    expect(t).toContain("0.4");
  });
});
