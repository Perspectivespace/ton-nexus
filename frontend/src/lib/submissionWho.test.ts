import { describe, expect, it } from "vitest";
import { submissionWho } from "./submissionWho";

describe("submissionWho", () => {
  it("username важнее имени, рядом внутренний id", () => {
    expect(submissionWho({ user_id: 190, username: "neonfox", first_name: "Маша" })).toEqual({
      name: "@neonfox",
      idLabel: "#190",
    });
  });

  it("без username показывает имя", () => {
    expect(submissionWho({ user_id: 7, username: null, first_name: "Петя" })).toEqual({
      name: "Петя",
      idLabel: "#7",
    });
  });

  it("без имени остаётся #id", () => {
    expect(submissionWho({ user_id: 3 })).toEqual({ name: "#3", idLabel: "#3" });
  });
});
