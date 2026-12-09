import { describe, expect, it } from "vitest";
import { REVIEW_BADGE, recentLine, reviewBadgeText, reviewCount, walletChangesText, walletCheck } from "./kassaReview";

describe("Касса: метка ручной проверки", () => {
  it("текст метки с текущим порогом", () => {
    expect(reviewBadgeText({ review_threshold_ton: "10" })).toBe("Крупная · проверь вручную · от 10 TON");
    expect(reviewBadgeText({ review_threshold_ton: "12.500000000" })).toBe("Крупная · проверь вручную · от 12.5 TON");
  });

  it("порог 0 или старый сервер: метка без порога", () => {
    expect(reviewBadgeText({ review_threshold_ton: "0" })).toBe(REVIEW_BADGE);
    expect(reviewBadgeText({})).toBe(REVIEW_BADGE);
  });

  it("считает помеченные", () => {
    expect(reviewCount([{ needs_review: true }, {}, { needs_review: false }, { needs_review: true }])).toBe(2);
  });

  it("сверка с привязанным кошельком", () => {
    expect(walletCheck({ linked_wallet_matches: true })).toEqual({ tone: "ok", text: "Адрес заявки совпадает с привязанным кошельком игрока" });
    expect(walletCheck({ linked_wallet_matches: false }).tone).toBe("warn");
    expect(walletCheck({ linked_wallet_matches: null }).text).toBe("Сейчас у игрока нет привязанного кошелька");
    expect(walletCheck({}).text).toBe("Сейчас у игрока нет привязанного кошелька");
  });

  it("сколько раз меняли кошелёк", () => {
    expect(walletChangesText(0)).toBeNull();
    expect(walletChangesText(undefined)).toBeNull();
    expect(walletChangesText(1)).toBe("Кошелёк отвязывали или меняли: 1 раз");
    expect(walletChangesText(3)).toBe("Кошелёк отвязывали или меняли: 3 раза");
    expect(walletChangesText(11)).toBe("Кошелёк отвязывали или меняли: 11 раз");
  });

  it("строка прошлой заявки", () => {
    expect(recentLine({ id: 5, amount: "3.000000000", status: "rejected", created_at: "x" }, () => "08 дек, 10:00")).toBe(
      "#5 · 3 TON · отклонена · 08 дек, 10:00",
    );
  });
});
