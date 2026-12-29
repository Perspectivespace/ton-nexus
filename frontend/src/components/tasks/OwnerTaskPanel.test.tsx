// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { OwnerTaskSummary } from "@/api/hooks";
import { OwnerTaskPanelView, actionLine, cancelConfirmText, violationConfirmText } from "./OwnerTaskPanel";

const task = {
  id: 7,
  title: "Подпишись на канал",
  description: "Скрин подписки",
  task_type: "manual_proof",
  target_url: null,
  reward: "0.10000000",
  total_slots: 10,
  filled_slots: 3,
  status: "active",
  min_level: 1,
  xp_reward: 10,
  creator_id: 2,
};
const S: OwnerTaskSummary = {
  task,
  pending: 2,
  paid_out: "0.3",
  creator_payout: "1",
  creator_commission: "0.1",
  platform_payout: "0",
  charged: "1.1",
  refundable: "0.55",
  commission_bp: 1000,
  log: [
    { id: 1, action: "add_slots", mode: "free", actor_id: 1, creator_delta: "0", platform_delta: "0.5", details: null, created_at: null },
    { id: 2, action: "cancel", mode: null, actor_id: 1, creator_delta: "-0.55", platform_delta: "0", details: null, created_at: null },
  ],
};
const noop = () => {};
const view = (s: OwnerTaskSummary) =>
  renderToStaticMarkup(
    <OwnerTaskPanelView summary={s} onCancel={noop} onRemove={noop} onAddSlots={noop} onPrice={noop} onEdit={noop} />,
  );

describe("OwnerTaskPanel", () => {
  it("сводка, режимы по умолчанию — с баланса создателя / создатель доплачивает", () => {
    const html = view(S);
    expect(html).toContain("Управление");
    expect(html).toContain("Можно вернуть");
    expect(html).toContain("0.55");
    expect(html).toContain("С баланса создателя");
    expect(html).toContain("Создатель доплачивает разницу");
    expect(html).toContain("Платформа");
    expect(html).toContain("Отменить задание");
    expect(html).toContain("Снять за нарушение");
    expect(html).not.toContain("Карточка услуги");
  });

  it("подтверждение снятия предупреждает, что остаток не вернётся автору", () => {
    expect(violationConfirmText(S)).toBe(
      "Остаток 0.55 TON не вернётся автору и останется платформе. Заявок на проверке: 2. Одобрение выплатит исполнителю, отказ оставит резерв платформе. Автору запишется нарушение. Снятие нельзя откатить.",
    );
    expect(violationConfirmText({ ...S, task: { ...task, task_type: "partner" } })).toContain("Бюджета нет");
    expect(violationConfirmText({ ...S, refundable: "0", pending: 0 })).toContain("Автору ничего не вернётся");
  });

  it("подтверждение отмены называет сумму возврата и заявки на проверке", () => {
    expect(cancelConfirmText(S)).toBe(
      "Создателю вернётся 0.55 TON за свободные места. Заявок на проверке: 2. Их можно будет одобрить или отклонить. Отмену нельзя откатить.",
    );
    const partner = { ...S, task: { ...task, task_type: "partner" } };
    expect(cancelConfirmText(partner)).toContain("Продажи закроются");
  });

  it("партнёрская услуга: форма карточки и «Закрыть продажи», без бюджета", () => {
    const html = view({ ...S, task: { ...task, task_type: "partner" } });
    expect(html).toContain("Карточка услуги");
    expect(html).toContain("Закрыть продажи");
    expect(html).not.toContain("Оплатил создатель");
    expect(html).not.toContain("С баланса создателя");
    expect(html).toContain("для следующих покупок");
  });

  it("черновик: плашка почему не активно, без кнопки активации", () => {
    const html = view({
      ...S,
      charged: "0",
      refundable: "0",
      pending: 0,
      task: { ...task, status: "draft", title: "HaizyStudio", filled_slots: 0, total_slots: 400, reward: "0.01" },
    });
    expect(html).toContain("Черновик: задание ещё не в ленте");
    expect(html).toContain("Автор ещё не оплатил бюджет");
    expect(html).toContain("Без оплаты активировать нельзя");
    expect(html).toContain("Не хватает только публикации с оплатой бюджета");
    expect(html).not.toContain("Активировать");
    expect(html).toContain("Отменить задание");
  });

  it("черновик с пустой ссылкой называет недостающее поле", () => {
    const html = view({
      ...S,
      task: { ...task, status: "draft", task_type: "visit", target_url: null },
    });
    expect(html).toContain("Не заполнено: ссылка");
  });

  it("отменённое — без действий", () => {
    const html = view({ ...S, task: { ...task, status: "cancelled" } });
    expect(html).toContain("отменено");
    expect(html).not.toContain("Добавить");
    expect(html).not.toContain("Снять за нарушение");
  });

  it("снятое за нарушение подписано отдельно от обычной отмены", () => {
    const html = view({
      ...S,
      task: { ...task, status: "cancelled" },
      log: [
        {
          id: 3,
          action: "remove_for_violation",
          mode: null,
          actor_id: 1,
          creator_delta: "0",
          platform_delta: "-0.5",
          details: JSON.stringify({ reason: "накрутка" }),
          created_at: null,
        },
      ],
    });
    expect(html).toContain("снято за нарушение");
    expect(actionLine({
      id: 3,
      action: "remove_for_violation",
      mode: null,
      actor_id: 1,
      creator_delta: "0",
      platform_delta: "-0.5",
      details: JSON.stringify({ reason: "накрутка" }),
      created_at: null,
    })).toBe("Снято за нарушение · платформа оставила себе 0.5 TON · накрутка");
  });

  it("строки журнала", () => {
    expect(actionLine(S.log[0])).toBe("Добавлены выполнения · платформа добавила 0.5 TON");
    expect(actionLine(S.log[1])).toBe("Отмена · возвращено создателю 0.55 TON");
  });
});
