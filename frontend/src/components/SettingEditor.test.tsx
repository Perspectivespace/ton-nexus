// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { SettingEditor } from "./SettingEditor";

const noop = async () => {};

describe("SettingEditor: вложенные объекты", () => {
  it("поля второго уровня (места рекламы) заполнены значениями", () => {
    const html = renderToStaticMarkup(
      <SettingEditor
        settingKey="city_ads"
        formId="f"
        onSave={noop}
        value={{
          min_level: 3,
          spots: { tower_line: { price_day: "1.25", enabled: false } },
          limits: { banner: { title_max: 14, subtitle_max: 18 } },
        }}
      />,
    );
    expect(html).toContain('value="1.25"');
    expect(html).toContain('value="14"');
    expect(html).toContain('value="18"');
    expect(html).toMatch(/<option value="0" selected="">Выкл<\/option>/);
    expect(html).toContain("Неделя показа");
    expect(html).toContain("строка 8.75 TON");
  });
});

describe("SettingEditor: «Лимиты вывода»", () => {
  it("общий потолок в сутки и его действие скрыты, остальные поля на месте", () => {
    const html = renderToStaticMarkup(
      <SettingEditor
        settingKey="withdraw_limits"
        formId="f"
        onSave={noop}
        value={{
          mode: "manual",
          review_threshold_ton: "10",
          max_per_request_ton: "50",
          daily_per_user_ton: "20",
          global_daily_ton: "0",
          global_cap_action: "refuse",
          cooldown_hours: 24,
          linked_wallet_only: true,
          alerts_enabled: true,
          alert_threshold_ton: "10",
        }}
      />,
    );
    expect(html).not.toContain("Общий потолок");
    expect(html).not.toContain("Когда общий потолок исчерпан");
    expect(html).toContain("В сутки на игрока");
    expect(html).toContain("Максимум за заявку");
  });
});
