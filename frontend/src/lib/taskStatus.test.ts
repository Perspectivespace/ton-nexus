import { describe, expect, it } from "vitest";
import { setLang } from "@/i18n";
import { pathAfterCreate, taskStatusLabel } from "./taskStatus";

describe("taskStatus", () => {
  it("после создания ведёт в карточку", () => {
    expect(pathAfterCreate(42)).toBe("/tasks/42");
  });

  it("статусы RU и EN", () => {
    setLang("ru");
    expect(taskStatusLabel("draft")).toBe("черновик");
    expect(taskStatusLabel("pending_approval")).toBe("на одобрении");
    expect(taskStatusLabel("rejected")).toBe("отклонено");
    setLang("en");
    expect(taskStatusLabel("draft")).toBe("draft");
    expect(taskStatusLabel("completed")).toBe("finished");
    setLang("ru");
  });
});
