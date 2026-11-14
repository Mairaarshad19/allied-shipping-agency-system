import { Icon, type IconName } from "./Icon";

const statusIcons: Record<string, IconName> = {
  new: "sparkles",
  booked: "file",
  in_transit: "ship",
  arrived: "check",
  delivered: "check",
  closed: "check",
  cancelled: "x",
  paid: "check",
  overdue: "clock",
  partly_paid: "check",
  issued: "file",
  not_invoiced: "file",
  estimate: "file",
  confirmed: "check",
  draft: "file",
  sent_for_review: "sparkles",
  approved: "check",
  final: "check",
  open: "sparkles",
  snoozed: "file",
  void: "x",
};

const statusHelp: Record<string, string> = {
  new: "Job created; booking or shipment work has not started yet.",
  booked: "Booking confirmed; shipment is not yet in transit.",
  in_transit: "Shipment is moving toward its destination.",
  arrived: "Shipment has arrived at the destination.",
  delivered: "Shipment has been delivered.",
  closed: "Job is complete and closed.",
  cancelled: "Job was cancelled.",
  not_invoiced: "No invoice has been issued for this job yet.",
  partly_paid: "An invoice balance remains after a partial payment.",
  overdue: "An invoice is past its due date and still has an outstanding balance.",
  paid: "The outstanding invoice balance has been paid.",
};

function labelFor(status: string) {
  return status.split("_").map((part) => part ? part[0].toUpperCase() + part.slice(1) : "").join(" ");
}

export function StatusBadge({ status }: { status: string }) {
  const help = statusHelp[status];
  return (
    <span
      className={`status-badge status-${status}`}
      title={help ?? labelFor(status)}
      aria-label={help ? `${labelFor(status)}: ${help}` : labelFor(status)}
    >
      <Icon name={statusIcons[status] ?? "file"} size={13} />
      <span>{labelFor(status)}</span>
    </span>
  );
}
