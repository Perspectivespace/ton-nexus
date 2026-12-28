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
import type { ReferralsOut } from "@/api/hooks";
import { ReferralsView } from "./Referrals";

const filled: ReferralsOut = {
  ref_code: "ref_1",
  bot_username: "nexusbot",
  invite_url: "https://t.me/nexusbot?start=ref_1",
  reward_ton: "0.05",
  target_level: 3,
  total_invited: 2,
  rewarded_count: 1,
  in_progress_count: 1,
  total_earned_ton: "0.05",
  invitees: [
    {
      id: 8,
      name: "Маша",
      username: "masha",
      invited_at: "2026-12-20T10:00:00+00:00",
      level: 2,
      xp: 40,
      progress_pct: 35,
      xp_current: 140,
      xp_target: 400,
      status: "in_progress",
      awarded_ton: null,
      awarded_at: null,
    },
    {
      id: 9,
      name: "Олег",
      username: null,
      invited_at: "2026-12-18T10:00:00+00:00",
      level: 3,
      xp: 10,
      progress_pct: 100,
      xp_current: 400,
      xp_target: 400,
      status: "rewarded",
      awarded_ton: "0.05",
      awarded_at: "2026-12-21T10:00:00+00:00",
    },
  ],
};

function markup(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("Приглашения", () => {
  it("ссылка, сводка, прогресс и полученная награда", () => {
    const html = markup(<ReferralsView status="ready" data={filled} />);
    const t = text(html);
    expect(t).toContain("Пригласить друзей");
    expect(html).toContain("https://t.me/nexusbot?start=ref_1");
    expect(t).toContain("Скопировать ссылку");
    expect(t).toContain("Поделиться в Telegram");
    expect(t).toContain("Приглашено");
    expect(t).toContain("Получили награду");
    expect(t).toContain("Всего заработано");
    expect(t).toContain("Маша");
    expect(t).toContain("@masha");
    expect(t).toContain("140 / 400 XP");
    expect(html).toContain('role="progressbar"');
    expect(html).toContain('aria-valuenow="35"');
    expect(t).toContain("Награда получена +0.05 TON");
    expect(html).toContain('href="/wallet"');
  });

  it("пустое состояние и код без ссылки", () => {
    const empty: ReferralsOut = { ...filled, invite_url: null, bot_username: null, total_invited: 0, rewarded_count: 0, in_progress_count: 0, total_earned_ton: "0", invitees: [] };
    const t = text(markup(<ReferralsView status="ready" data={empty} />));
    expect(t).toContain("Пока никого нет");
    expect(t).toContain("ref_1");
    expect(t).toContain("Скопировать код");
    expect(t).toContain("Ссылка появится");
    expect(t).not.toContain("https://t.me/");
  });

  it("ошибка загрузки без запасных цифр", () => {
    const t = text(markup(<ReferralsView status="error" />));
    expect(t).toContain("не загрузились");
    expect(t).not.toContain("0.05");
    expect(t).not.toContain("ref_");
  });
});
