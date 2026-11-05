import { describe, expect, it } from "vitest";
import { getInvoiceAvailability } from "./invoiceEligibility";

describe("getInvoiceAvailability", () => {
  it("offers confirmed sell charges that have not been invoiced", () => {
    expect(getInvoiceAvailability([
      { id: "charge-1", side: "sell", status: "confirmed", is_invoiced: false },
      { id: "charge-2", side: "sell", status: "confirmed", is_invoiced: true },
      { id: "charge-3", side: "buy", status: "confirmed", is_invoiced: false },
    ])).toEqual({
      kind: "ready",
      charges: [{ id: "charge-1", side: "sell", status: "confirmed", is_invoiced: false }],
    });
  });

  it("explains that an estimate must be confirmed first", () => {
    expect(getInvoiceAvailability([
      { id: "charge-1", side: "sell", status: "estimate", is_invoiced: false },
    ])).toEqual({
      kind: "message",
      message: "1 sell charge is still an estimate. Confirm it first.",
    });
  });

  it("reports when there are no sell charges or all are already invoiced", () => {
    expect(getInvoiceAvailability([])).toEqual({ kind: "message", message: "No sell charges yet." });
    expect(getInvoiceAvailability([
      { id: "charge-1", side: "sell", status: "confirmed", is_invoiced: true },
    ])).toEqual({ kind: "message", message: "All sell charges are already invoiced." });
  });
});
