export interface InvoiceableCharge {
  id: string;
  side: string;
  status: string;
  is_invoiced: boolean;
}

export type InvoiceAvailability<T extends InvoiceableCharge = InvoiceableCharge> =
  | { kind: "ready"; charges: T[] }
  | { kind: "message"; message: string };

export function getInvoiceAvailability<T extends InvoiceableCharge>(charges: T[]): InvoiceAvailability<T> {
  const sellCharges = charges.filter((charge) => charge.side === "sell" && charge.status !== "void");
  if (!sellCharges.length) {
    return { kind: "message", message: "No sell charges yet." };
  }

  const invoiceable = sellCharges.filter((charge) => charge.status === "confirmed" && !charge.is_invoiced);
  if (invoiceable.length) {
    return { kind: "ready", charges: invoiceable };
  }

  const estimates = sellCharges.filter((charge) => charge.status === "estimate" && !charge.is_invoiced);
  if (estimates.length) {
    const count = estimates.length;
    return {
      kind: "message",
      message: `${count} sell charge${count === 1 ? "" : "s"} ${count === 1 ? "is" : "are"} still an estimate. Confirm ${count === 1 ? "it" : "them"} first.`,
    };
  }

  if (sellCharges.every((charge) => charge.is_invoiced)) {
    return { kind: "message", message: "All sell charges are already invoiced." };
  }

  return { kind: "message", message: "No confirmed sell charges available to invoice." };
}
