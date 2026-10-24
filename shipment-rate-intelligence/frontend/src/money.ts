export function formatMoney(amount: string | null | undefined, currency: string): string {
  if (amount == null) return "—";
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(amount);
  if (!match) throw new RangeError("Money amounts must be decimal strings.");

  let whole = BigInt(match[2]);
  let cents = BigInt((match[3] ?? "").padEnd(2, "0").slice(0, 2));
  if ((match[3] ?? "")[2] >= "5") cents += 1n;
  if (cents === 100n) {
    whole += 1n;
    cents = 0n;
  }

  const isNegative = match[1] === "-";
  const number = isNegative ? (whole === 0n ? -1n : -whole) : whole;
  const formatter = new Intl.NumberFormat("en", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return formatter
    .formatToParts(number)
    .map((part) => {
      if (part.type === "fraction") return cents.toString().padStart(2, "0");
      if (isNegative && whole === 0n && part.type === "integer") return "0";
      return part.value;
    })
    .join("");
}
