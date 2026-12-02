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
import { Help, HelpView, SHOW_FAIR_PLAY, isAmbassadorRole } from "./Help";

const me = {
  id: 1, telegram_id: 1, username: "p", first_name: "Игрок", balance: "1", xp: 0, level: 3,
  focus_tokens: 0, block_tokens: 0, success_boost_bp: 0,
  is_ambassador: false, is_admin: false, is_owner: false, can_deploy: false,
};

const facts: HelpFacts = {
  deposit: { enabled: true, min_ton: "0.4", max_ton: "10000" },
  withdraw: { min_ton: "1.25" },
  ads: { min_level: 4, min_days: 2, max_days: 14, price_per_day: { line: "2", banner: "0.8", neon: "0.4", facade_screen: "3" } },
  arena: { commission_bp: 500, commission_percent: "5", stake_ton: "0.2", fill_timeout_s: 180 },
  visit: { reward_ton: "0.02", commission_bp: 2500, commission_percent: "25" },
};

function render(node: ReactNode, seed: Record<string, unknown>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  for (const [k, v] of Object.entries(seed)) qc.setQueryData(k.split("/"), v);
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
}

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

  it("пополнение закрыто — без инструкции с суммами", () => {
    const t = render(<Help />, { help: { ...facts, deposit: { ...facts.deposit, enabled: false } }, me });
    expect(t).toContain("Пополнение сейчас закрыто");
    expect(t).not.toContain("Минимум — 0.4");
  });

  it("сводка не пришла — нет запасных чисел", () => {
    const html = renderToStaticMarkup(
      <HelpView status="error" ambassador={false} lang="ru" />,
    ).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
    expect(html).toContain("не загрузились");
    expect(html).not.toContain("0.2");
    expect(html).not.toContain("0.01");
    expect(html).not.toContain("{depositMin}");
    expect(html).not.toContain("Минимум —");
  });
});
