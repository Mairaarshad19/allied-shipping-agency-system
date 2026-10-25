import { describe, expect, it } from "vitest";
import { formatMoney } from "./money";

describe("formatMoney", () => {
  it("preserves the API decimal value without converting through floating point", () => {
    expect(formatMoney("9007199254740993.45", "USD")).toBe("$9,007,199,254,740,993.45");
  });
});
