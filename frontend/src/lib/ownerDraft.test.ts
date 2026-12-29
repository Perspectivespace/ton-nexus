import { describe, expect, it } from "vitest";
import { draftMissingFields, draftOwnerBody, draftOwnerTitle } from "./ownerDraft";

const filled = {
  title: "HaizyStudio",
  description: "Перейди по ссылке",
  task_type: "visit",
  target_url: "https://example.org",
  reward: "0.01",
  total_slots: 400,
};

describe("черновик для кабинета владельца", () => {
  it("заполненная карточка без пустых полей", () => {
    expect(draftMissingFields(filled)).toEqual([]);
    expect(draftOwnerTitle()).toContain("Черновик");
    expect(draftOwnerBody(filled)).toContain("не оплатил бюджет");
    expect(draftOwnerBody(filled)).toContain("Без оплаты активировать нельзя");
  });

  it("перечисляет незаполненные поля перехода", () => {
    expect(
      draftMissingFields({
        ...filled,
        title: "Hi",
        description: "x",
        target_url: "  ",
        reward: "0",
        total_slots: 0,
      }),
    ).toEqual(["название", "описание", "ссылка", "награда", "число выполнений"]);
  });

  it("партнёрская услуга: без бюджета, нужен партнёр", () => {
    const partner = { ...filled, task_type: "partner", partner_user_id: null };
    expect(draftMissingFields(partner)).toEqual(["партнёр"]);
    expect(draftOwnerBody(partner)).toContain("Бюджет не списывается");
    expect(draftOwnerBody(partner)).not.toContain("Активировать");
  });
});
