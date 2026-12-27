import { describe, expect, it } from "vitest";
import { cityPauseBlocks, cityPauseStaff, cityPauseToggleHref } from "./cityPause";

describe("пауза города на клиенте", () => {
  it("заглушка для игрока, админа и амбассадора", () => {
    expect(cityPauseBlocks({ city_paused: true, is_owner: false, can_deploy: false })).toBe(true);
    expect(cityPauseBlocks({ city_paused: true, is_owner: true, can_deploy: false })).toBe(false);
    expect(cityPauseBlocks({ city_paused: true, is_owner: false, can_deploy: true })).toBe(false);
    expect(cityPauseBlocks({ city_paused: false, is_owner: false, can_deploy: false })).toBe(false);
    expect(cityPauseBlocks(null)).toBe(false);
  });

  it("плашка только владельцу и деплоеру", () => {
    expect(cityPauseStaff({ is_owner: true, can_deploy: false })).toBe(true);
    expect(cityPauseStaff({ is_owner: false, can_deploy: true })).toBe(true);
    expect(cityPauseStaff({ is_owner: false, can_deploy: false })).toBe(false);
  });

  it("ссылка ведёт к переключателю", () => {
    expect(cityPauseToggleHref({ is_owner: true, can_deploy: false })).toBe("/owner#city-pause");
    expect(cityPauseToggleHref({ is_owner: false, can_deploy: true })).toBe("/deploy#city-pause");
  });
});
