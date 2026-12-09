import { describe, expect, it } from "vitest";
import { setLang } from "@/i18n";
import { mskWhen, withdrawLimitsView } from "./withdrawLimitsHint";

// 8 декабря 2026, 12:00 МСК = 09:00 UTC
const NOON = "2026-12-08T09:00:00Z";
const RESET = "2026-12-08T21:00:00Z"; // 9 декабря 00:00 МСК

const base = { min_ton: "0.2", linked_wallet_only: true, server_now: NOON, day_reset_at: RESET };

describe("подсказка с лимитами вывода", () => {
  it("обычный случай: минимум, максимум, доступно сегодня", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "50", daily_per_user_ton: "20", remaining_today_ton: "20" });
    expect(v.lines).toEqual(["Минимум 0.2 TON · максимум 20 TON за заявку", "Сегодня доступно 20 из 20 TON"]);
    expect(v.blocked).toBeNull();
    expect(v.effectiveMax).toBe(20);
  });

  it("сутки частично использованы: эффективный максимум честно меньше", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "50", daily_per_user_ton: "20", remaining_today_ton: "8" });
    expect(v.lines[0]).toBe("Минимум 0.2 TON · максимум 8 TON за заявку");
    expect(v.lines[1]).toBe("Сегодня доступно 8 из 20 TON");
    expect(v.effectiveMax).toBe(8);
  });

  it("максимум за заявку меньше остатка: показываем его", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "5", daily_per_user_ton: "20", remaining_today_ton: "18" });
    expect(v.lines[0]).toBe("Минимум 0.2 TON · максимум 5 TON за заявку");
    expect(v.effectiveMax).toBe(5);
  });

  it("0 — без лимита: часть не показывается", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "0", daily_per_user_ton: "0", remaining_today_ton: null });
    expect(v.lines).toEqual(["Минимум 0.2 TON"]);
    expect(v.effectiveMax).toBeNull();
  });

  it("пауза идёт: следующая заявка сегодня", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "50", daily_per_user_ton: "20", remaining_today_ton: "15", cooldown_until: "2026-12-08T15:40:00Z" });
    expect(v.blocked).toBe("Следующая заявка: сегодня в 18:40 МСК");
  });

  it("на сегодня ничего не осталось: следующая заявка после 00:00 МСК", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "50", daily_per_user_ton: "20", remaining_today_ton: "0.1" });
    expect(v.blocked).toBe("Следующая заявка: завтра в 00:00 МСК");
  });

  it("пауза кончается позже сброса суток: берём более позднее", () => {
    setLang("ru");
    const v = withdrawLimitsView({ ...base, daily_per_user_ton: "20", remaining_today_ton: "0", cooldown_until: "2026-12-09T06:05:00Z" });
    expect(v.blocked).toBe("Следующая заявка: завтра в 09:05 МСК");
  });

  it("английский", () => {
    setLang("en");
    const v = withdrawLimitsView({ ...base, max_per_request_ton: "50", daily_per_user_ton: "20", remaining_today_ton: "8" });
    expect(v.lines).toEqual(["Minimum 0.2 TON · maximum 8 TON per request", "Available today: 8 of 20 TON"]);
    const b = withdrawLimitsView({ ...base, daily_per_user_ton: "20", remaining_today_ton: "0" });
    expect(b.blocked).toBe("Next request: tomorrow at 00:00 MSK");
    setLang("ru");
  });

  it("старый сервер без новых полей: только минимум", () => {
    setLang("ru");
    expect(withdrawLimitsView({ min_ton: "0.2" }).lines).toEqual(["Минимум 0.2 TON"]);
    expect(withdrawLimitsView(undefined).lines).toEqual([]);
  });

  it("дата дальше завтра", () => {
    setLang("ru");
    expect(mskWhen(Date.parse("2026-12-11T06:05:00Z"), Date.parse(NOON))).toBe("11.12 в 09:05 МСК");
  });
});

import { isHiddenKey } from "./settingsMeta";

describe("кабинет владельца: общий потолок скрыт", () => {
  it("поля общего потолка не показываются только в «Лимитах вывода»", () => {
    expect(isHiddenKey("withdraw_limits", "global_daily_ton")).toBe(true);
    expect(isHiddenKey("withdraw_limits", "global_cap_action")).toBe(true);
    expect(isHiddenKey("withdraw_limits", "daily_per_user_ton")).toBe(false);
    expect(isHiddenKey("min_withdraw_ton", "global_daily_ton")).toBe(false);
  });
});
