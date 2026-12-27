"""Server-side checks that turn a provider result into a valid proposal, or a question.

Nothing here guesses: an unclear job, date or money value becomes a question.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ACTION_WHITELIST = (
    "add_event", "set_eta", "add_container", "set_container_number",
    "add_reference", "add_charge", "record_payment", "add_note",
)
APPLY_SUPPORTED = frozenset(ACTION_WHITELIST)
CONTAINER_RE = re.compile(r"^[A-Z]{4}[0-9]{7}$")
REFERENCE_TYPES = ("legacy_booking_id", "bl_number", "shipping_line_booking_ref", "cro_ref", "other")
SIZE_TYPES = ("20", "40", "40HC", "other")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
MAX_FUTURE = timedelta(minutes=5)


@dataclass(frozen=True)
class Question:
    text: str


@dataclass(frozen=True)
class Valid:
    payload: dict[str, Any]
    summary: str


@dataclass(frozen=True)
class JobFacts:
    job_number: str
    org_timezone: str
    event_types: dict[str, str]  # code -> name
    containers: list[dict[str, Any]]  # id, container_number
    voyages: list[dict[str, Any]]  # id, eta
    charge_codes: tuple[str, ...] = ()
    invoices: tuple[dict[str, Any], ...] = ()
    bills: tuple[dict[str, Any], ...] = ()


def _text(payload: dict[str, Any], key: str, limit: int) -> str | None:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def _datetime(raw: Any, tz_name: str, label: str, allow_future: bool) -> datetime | Question:
    """Parse an ISO datetime with a date and a time. Naive values use the organization timezone."""
    if not isinstance(raw, str) or not DATETIME_RE.match(raw.strip()):
        return Question(f"What is the exact date and time for the {label}? I need both, for example 2026-10-24 14:30.")
    try:
        parsed = datetime.fromisoformat(raw.strip())
        zone = ZoneInfo(tz_name)
    except (ValueError, ZoneInfoNotFoundError):
        return Question(f"I could not read that date and time for the {label}. Please write it like 2026-10-24 14:30.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    if not allow_future and parsed > datetime.now(timezone.utc) + MAX_FUTURE:
        return Question(f"That {label} is in the future. Please check the date and time.")
    return parsed


def _local(value: datetime, tz_name: str) -> str:
    return value.astimezone(ZoneInfo(tz_name)).strftime("%d %b %Y, %H:%M")


def _money(payload: dict[str, Any], key: str) -> Decimal | Question:
    raw = payload.get(key)
    if not isinstance(raw, str):  # floats and numbers are refused: money is exact text
        return Question("What is the exact amount? Please give it as a number, for example 1250.50.")
    try:
        amount = Decimal(raw.strip())
    except InvalidOperation:
        return Question("I could not read that amount. Please give it as a number, for example 1250.50.")
    if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -4 or amount >= Decimal("1e14"):
        return Question("That amount is not valid. Please give a positive number with at most 4 decimals.")
    return amount


def _currency(payload: dict[str, Any]) -> str | Question:
    value = payload.get("currency")
    if isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value.strip()):
        return value.strip()
    return Question("Which currency is this in (for example PKR or USD)?")


def _pick(items: list[dict[str, Any]], wanted: Any, noun: str) -> dict[str, Any] | Question:
    """Choose a container or voyage of this job. Only an exact id or a single candidate is accepted."""
    if wanted is not None:
        match = next((item for item in items if str(item["id"]) == str(wanted)), None)
        if match is None:
            return Question(f"I could not find that {noun} on this job. Which one do you mean?")
        return match
    if len(items) == 1:
        return items[0]
    if not items:
        return Question(f"This job has no {noun} yet. Add it first.")
    options = ", ".join(str(item.get("label", item["id"])) for item in items)
    return Question(f"Which {noun} do you mean? Choose from {options}.")


def validate_proposal(action_type: str, payload: dict[str, Any], facts: JobFacts) -> Valid | Question:
    job = facts.job_number
    tz = facts.org_timezone
    notes = _text(payload, "notes", 2000)

    if action_type == "add_event":
        code = payload.get("event_type")
        if not isinstance(code, str) or code not in facts.event_types:
            return Question("Which event was it? " + ", ".join(sorted(facts.event_types.values())) + ".")
        when = _datetime(payload.get("occurred_at"), tz, "event", allow_future=False)
        if isinstance(when, Question):
            return when
        clean = {"event_type": code, "occurred_at": when.isoformat()}
        if notes:
            clean["notes"] = notes
        return Valid(clean, f"Save: {facts.event_types[code]} on {job}, {_local(when, tz)}?")

    if action_type == "set_eta":
        when = _datetime(payload.get("eta"), tz, "ETA", allow_future=True)
        if isinstance(when, Question):
            return when
        voyage = _pick(facts.voyages, payload.get("voyage_id"), "voyage")
        if isinstance(voyage, Question):
            return voyage
        return Valid({"voyage_id": str(voyage["id"]), "eta": when.isoformat()},
                     f"Save: ETA for {job} is {_local(when, tz)}?")

    if action_type == "add_container":
        size = payload.get("size_type")
        if size not in SIZE_TYPES:
            return Question("What size is the container: 20, 40, 40HC or other?")
        clean: dict[str, Any] = {"size_type": size}
        number = payload.get("container_number")
        if number is not None:
            number = str(number).strip().upper()
            if not CONTAINER_RE.match(number):
                return Question("A container number is 4 letters and 7 digits, like MSKU1234567. What is it?")
            if any(c["container_number"] == number for c in facts.containers):
                return Question(f"{number} is already on {job}.")
            clean["container_number"] = number
        if notes:
            clean["notes"] = notes
        label = clean.get("container_number", "number not known yet")
        return Valid(clean, f"Save: add {size} container ({label}) to {job}?")

    if action_type == "set_container_number":
        number = str(payload.get("container_number") or "").strip().upper()
        if not CONTAINER_RE.match(number):
            return Question("A container number is 4 letters and 7 digits, like MSKU1234567. What is it?")
        if any(c["container_number"] == number for c in facts.containers):
            return Question(f"{number} is already on {job}.")
        target = _pick(facts.containers, payload.get("container_id"), "container")
        if isinstance(target, Question):
            return target
        return Valid({"container_id": str(target["id"]), "container_number": number},
                     f"Save: container number {number} on {job}?")

    if action_type == "add_reference":
        kind = payload.get("reference_type")
        value = _text(payload, "reference_value", 200)
        if kind not in REFERENCE_TYPES:
            return Question("What kind of reference is it: legacy booking ID, BL number, shipping line booking, CRO or other?")
        if value is None:
            return Question("What is the reference value?")
        return Valid({"reference_type": kind, "reference_value": value}, f"Save: {kind} {value} on {job}?")

    if action_type == "add_charge":
        code = payload.get("charge_code")
        if code not in facts.charge_codes:
            return Question("Which charge code should be used? Available codes are " + ", ".join(facts.charge_codes) + ".")
        description = _text(payload, "description", 300)
        if description is None:
            return Question("What is the charge for?")
        side = payload.get("side")
        if side not in ("buy", "sell"):
            return Question("Is this a cost we pay (buy) or a charge to the client (sell)?")
        amount = _money(payload, "amount")
        currency = _currency(payload)
        for item in (amount, currency):
            if isinstance(item, Question):
                return item
        return Valid({"charge_code": code, "description": description, "side": side, "amount": format(amount, "f"), "currency": currency},
                     f"Save: {side} charge {description}, {format(amount, 'f')} {currency}, on {job}?")

    if action_type == "record_payment":
        direction = payload.get("direction")
        if direction not in ("received", "made"):
            return Question("Was this payment received from the client or made to a supplier?")
        amount = _money(payload, "amount")
        currency = _currency(payload)
        for item in (amount, currency):
            if isinstance(item, Question):
                return item
        key = "invoice_id" if direction == "received" else "bill_id"
        targets = facts.invoices if direction == "received" else facts.bills
        target = _pick(list(targets), payload.get(key), "invoice" if direction == "received" else "supplier bill")
        if isinstance(target, Question):
            return target
        if target["currency"] != currency:
            return Question("The payment currency must match the selected invoice or bill. What currency was paid?")
        method = _text(payload, "method", 100)
        if not method:
            return Question("How was the payment made, for example bank transfer or cash?")
        clean = {"direction": direction, "amount": format(amount, "f"), "currency": currency,
                 key: str(target["id"]), "method": method}
        if currency != target["base_currency"]:
            raw = payload.get("exchange_rate_to_base")
            try:
                rate = Decimal(raw) if isinstance(raw, str) else Decimal(0)
            except InvalidOperation:
                rate = Decimal(0)
            if not rate.is_finite() or rate <= 0 or rate >= Decimal("1e10") or rate.as_tuple().exponent < -8:
                return Question("What is the exact exchange rate to the base currency for this payment?")
            clean["exchange_rate_to_base"] = format(rate, "f")
        return Valid(clean, f"Save: payment {direction} {format(amount, 'f')} {currency} on {job}?")

    if action_type == "add_note":
        if notes is None:
            return Question("What should the note say?")
        return Valid({"notes": notes}, f"Save: note on {job}: {notes[:120]}?")

    return Question("I can't do that.")  # unreachable: caller checks the whitelist
