import json
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .read_models import json_safe
from .write_routes import (
    WriteModel,
    _context,
    _created,
    _idempotency_start,
    _job,
    _outbox,
    _transaction,
)

router = APIRouter()


class DocumentCreate(WriteModel):
    document_code: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    container_id: UUID | None = None
    voyage_id: UUID | None = None


class VersionCreate(WriteModel):
    filename: str = Field(min_length=1, max_length=500)
    mime: str = Field(min_length=1, max_length=200)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    storage_key: str = Field(min_length=1, max_length=1000)
    status: Literal["draft", "sent_for_review", "approved", "final"] = "draft"
    notes: str | None = Field(default=None, max_length=2000)


class ForwardCreate(WriteModel):
    version_id: UUID
    to_party_id: UUID | None = None
    to_contact: str | None = Field(default=None, max_length=300)
    channel: Literal["email", "whatsapp", "hand", "courier", "other"]
    forwarded_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)


class InvoiceCreate(WriteModel):
    charge_ids: list[UUID] = Field(min_length=1)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    due_date: date | None = None


class BillLineCreate(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(default=Decimal(1), gt=0, max_digits=18, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=18, decimal_places=4)

    @field_validator("unit_price", mode="before")
    @classmethod
    def require_money_string(cls, value):
        if not isinstance(value, str):
            raise ValueError("Money values must be strings.")
        return value


class SupplierBillCreate(WriteModel):
    supplier_id: UUID
    bill_number: str = Field(min_length=1, max_length=100)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    due_date: date | None = None
    lines: list[BillLineCreate] = Field(min_length=1)


class PaymentCreate(WriteModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    method: str = Field(min_length=1, max_length=100)
    reference: str | None = Field(default=None, max_length=200)
    paid_at: datetime | None = None
    exchange_rate_to_base: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)

    @field_validator("amount", mode="before")
    @classmethod
    def require_money_string(cls, value):
        if not isinstance(value, str):
            raise ValueError("Money values must be strings.")
        return value


class SnoozeReminder(WriteModel):
    until_at: datetime


def _verify_job_child(connection, org_id: UUID, table: str, child_id: UUID | None, job_id: UUID):
    if child_id is None:
        return
    if connection.execute(
        f"SELECT 1 FROM {table} WHERE org_id = %s AND id = %s AND job_id = %s",
        (org_id, child_id, job_id),
    ).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"{table[:-1].capitalize()} not found.")


def _invoice_status_sync(connection, org_id: UUID, job_id: UUID):
    connection.execute("SELECT sync_job_financial_status(%s, %s)", (org_id, job_id))


@router.post("/jobs/{job_id}/documents", status_code=201)
def create_document(
    job_id: UUID,
    body: DocumentCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        document_type = connection.execute(
            "SELECT id FROM document_types WHERE org_id = %s AND code = %s AND is_active",
            (claims.org_id, body.document_code),
        ).fetchone()
        if document_type is None:
            raise HTTPException(status_code=422, detail="Document type is not available for this organization.")
        _verify_job_child(connection, claims.org_id, "containers", body.container_id, job_id)
        _verify_job_child(connection, claims.org_id, "voyages", body.voyage_id, job_id)
        row = connection.execute(
            """
            INSERT INTO documents (org_id, job_id, document_type_id, title, container_id, voyage_id, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, document_type_id, title, container_id, voyage_id, created_at
            """,
            (claims.org_id, job_id, document_type["id"], body.title, body.container_id, body.voyage_id, claims.user_id),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.document.created", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/documents/{document_id}/versions", status_code=201)
def create_document_version(
    document_id: UUID,
    body: VersionCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        document = connection.execute(
            "SELECT job_id FROM documents WHERE org_id = %s AND id = %s",
            (claims.org_id, document_id),
        ).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        row = connection.execute(
            """
            INSERT INTO document_versions
                (org_id, document_id, filename, mime, size_bytes, sha256, storage_key, status, uploaded_by, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, version_no, filename, mime, size_bytes, sha256, storage_key, status, created_at
            """,
            (claims.org_id, document_id, body.filename, body.mime, body.size_bytes, body.sha256,
             body.storage_key, body.status, claims.user_id, body.notes),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.document.version.created", "job", document["job_id"], dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/documents/{document_id}/forwards", status_code=201)
def create_document_forward(
    document_id: UUID,
    body: ForwardCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        document = connection.execute(
            "SELECT d.job_id FROM documents d WHERE d.org_id = %s AND d.id = %s",
            (claims.org_id, document_id),
        ).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        version = connection.execute(
            "SELECT id FROM document_versions WHERE org_id = %s AND document_id = %s AND id = %s",
            (claims.org_id, document_id, body.version_id),
        ).fetchone()
        if version is None:
            raise HTTPException(status_code=404, detail="Document version not found.")
        if body.to_party_id and connection.execute(
            "SELECT 1 FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL",
            (claims.org_id, body.to_party_id),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Forwarding party not found.")
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        row = connection.execute(
            """
            INSERT INTO document_forwards
                (org_id, version_id, to_party_id, to_contact, channel, forwarded_at, forwarded_by, notes)
            VALUES (%s, %s, %s, %s, %s, coalesce(%s, now()), %s, %s)
            RETURNING id, version_id, to_party_id, to_contact, channel, forwarded_at, notes
            """,
            (claims.org_id, body.version_id, body.to_party_id, body.to_contact, body.channel,
             body.forwarded_at, claims.user_id, body.notes),
        ).fetchone()
        _outbox(connection, claims.org_id, "job.document.forwarded", "job", document["job_id"], dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/jobs/{job_id}/invoices", status_code=201)
def create_invoice(
    job_id: UUID,
    body: InvoiceCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        if len(body.charge_ids) != len(set(body.charge_ids)):
            raise HTTPException(status_code=422, detail="A selling charge may appear only once.")
        if connection.execute(
            """
            SELECT 1 FROM invoice_lines
            WHERE org_id = %s AND job_charge_id = ANY(%s::uuid[])
            LIMIT 1
            """,
            (claims.org_id, body.charge_ids),
        ).fetchone():
            raise HTTPException(status_code=409, detail="One or more selected sell charges have already been invoiced.")
        job = connection.execute(
            """
            SELECT j.client_id, o.base_currency
            FROM jobs j JOIN organizations o ON o.id = j.org_id
            WHERE j.org_id = %s AND j.id = %s
            """,
            (claims.org_id, job_id),
        ).fetchone()
        charges = connection.execute(
            """
            SELECT id, description, quantity, unit_amount, amount, currency,
                   exchange_rate_to_base, rate_locked_at, amount_base
            FROM job_charges
            WHERE org_id = %s AND job_id = %s AND id = ANY(%s::uuid[])
              AND status = 'confirmed' AND side = 'sell'
            ORDER BY id
            """,
            (claims.org_id, job_id, body.charge_ids),
        ).fetchall()
        if len(charges) != len(set(body.charge_ids)):
            raise HTTPException(status_code=404, detail="One or more confirmed selling charges were not found.")
        currencies = {charge["currency"] for charge in charges}
        if len(currencies) != 1:
            raise HTTPException(status_code=422, detail="Invoice charges must all use the same currency.")
        currency = next(iter(currencies))
        if body.currency is not None and body.currency != currency:
            raise HTTPException(status_code=422, detail="Invoice currency must match the selected sell charges.")
        if currency != job["base_currency"] and any(
            charge["exchange_rate_to_base"] is None
            or charge["rate_locked_at"] is None
            or charge["amount_base"] is None
            for charge in charges
        ):
            raise HTTPException(
                status_code=422,
                detail="Lock an exchange rate for every foreign-currency sell charge before invoicing.",
            )
        if currency == job["base_currency"]:
            invoice_fx_rate = Decimal(1)
            fx_source = "identity"
        else:
            line_amounts = [
                (charge["quantity"] * charge["unit_amount"]).quantize(
                    Decimal("0.0001"),
                    rounding=ROUND_HALF_UP,
                )
                for charge in charges
            ]
            total_amount = sum(line_amounts, Decimal(0))
            total_base_amount = sum(
                (amount * charge["exchange_rate_to_base"]).quantize(
                    Decimal("0.0001"),
                    rounding=ROUND_HALF_UP,
                )
                for amount, charge in zip(line_amounts, charges)
            )
            if total_amount:
                invoice_fx_rate = (total_base_amount / total_amount).quantize(
                    Decimal("0.00000001"),
                    rounding=ROUND_HALF_UP,
                )
            else:
                invoice_fx_rate = (
                    sum((charge["exchange_rate_to_base"] for charge in charges), Decimal(0))
                    / len(charges)
                ).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
            fx_source = "manual"
        snapshot = {
            "job_id": str(job_id),
            "client_id": str(job["client_id"]),
            "charges": [json_safe(dict(charge)) for charge in charges],
        }
        invoice = connection.execute(
            """
            INSERT INTO invoices
                (org_id, job_id, invoice_number, status, currency, base_currency, fx_rate, fx_source,
                 fx_locked_at, subtotal, tax_total, total, due_date, snapshot, client_id)
            VALUES (%s, %s, NULL, 'draft', %s, %s, %s, %s, now(), 0, 0, 0, %s, %s, %s)
            RETURNING id, invoice_number, status, currency, subtotal, tax_total, total, due_date
            """,
            (claims.org_id, job_id, currency, job["base_currency"], invoice_fx_rate, fx_source, body.due_date,
             json.dumps(snapshot), job["client_id"]),
        ).fetchone()
        for index, charge in enumerate(charges, start=1):
            connection.execute(
                """
                INSERT INTO invoice_lines
                    (org_id, invoice_id, line_no, description, quantity, unit_price, amount, job_charge_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (claims.org_id, invoice["id"], index, charge["description"] or "Freight charge",
                 charge["quantity"], charge["unit_amount"], charge["amount"], charge["id"]),
            )
        invoice = connection.execute(
            "SELECT id, invoice_number, status, currency, subtotal, tax_total, total, due_date "
            "FROM invoices WHERE org_id = %s AND id = %s",
            (claims.org_id, invoice["id"]),
        ).fetchone()
        _outbox(connection, claims.org_id, "invoice.created", "job", job_id, dict(invoice))
        return _created(connection, claims, idempotency_key, dict(invoice))


@router.post("/invoices/{invoice_id}/issue")
def issue_invoice(invoice_id: UUID, body: WriteModel, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        invoice = connection.execute(
            "SELECT job_id, status FROM invoices WHERE org_id = %s AND id = %s FOR UPDATE",
            (claims.org_id, invoice_id),
        ).fetchone()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        if invoice["status"] != "draft":
            raise HTTPException(status_code=409, detail="Only a draft invoice can be issued.")
        row = connection.execute(
            """
            UPDATE invoices SET status = 'issued', issue_date = current_date, issued_by = %s
            WHERE org_id = %s AND id = %s
            RETURNING id, invoice_number, status, total, issue_date, due_date
            """,
            (claims.user_id, claims.org_id, invoice_id),
        ).fetchone()
        _invoice_status_sync(connection, claims.org_id, invoice["job_id"])
        _outbox(connection, claims.org_id, "invoice.issued", "job", invoice["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/invoices/{invoice_id}/void")
def void_invoice(invoice_id: UUID, body: WriteModel, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        invoice = connection.execute(
            "SELECT job_id, status FROM invoices WHERE org_id = %s AND id = %s FOR UPDATE",
            (claims.org_id, invoice_id),
        ).fetchone()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        if invoice["status"] == "void":
            raise HTTPException(status_code=409, detail="Invoice is already void.")
        row = connection.execute(
            """
            UPDATE invoices SET status = 'void', voided_at = now(), void_reason = %s
            WHERE org_id = %s AND id = %s
            RETURNING id, invoice_number, status, voided_at
            """,
            (body.reason or "Voided by user", claims.org_id, invoice_id),
        ).fetchone()
        _invoice_status_sync(connection, claims.org_id, invoice["job_id"])
        _outbox(connection, claims.org_id, "invoice.voided", "job", invoice["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/jobs/{job_id}/supplier-bills", status_code=201)
def create_supplier_bill(
    job_id: UUID,
    body: SupplierBillCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        _job(connection, claims.org_id, job_id)
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        if connection.execute(
            "SELECT 1 FROM parties WHERE org_id = %s AND id = %s AND deleted_at IS NULL",
            (claims.org_id, body.supplier_id),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Supplier not found.")
        bill = connection.execute(
            """
            INSERT INTO supplier_bills (org_id, job_id, supplier_id, bill_number, currency, due_date)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, supplier_id, bill_number, currency, due_date, status
            """,
            (claims.org_id, job_id, body.supplier_id, body.bill_number, body.currency, body.due_date),
        ).fetchone()
        for line in body.lines:
            connection.execute(
                """
                INSERT INTO supplier_bill_lines (org_id, bill_id, description, quantity, unit_price)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (claims.org_id, bill["id"], line.description, line.quantity, line.unit_price),
            )
        bill = connection.execute(
            "SELECT id, supplier_id, bill_number, currency, amount, due_date, status "
            "FROM supplier_bills WHERE org_id = %s AND id = %s",
            (claims.org_id, bill["id"]),
        ).fetchone()
        _outbox(connection, claims.org_id, "supplier_bill.created", "job", job_id, dict(bill))
        return _created(connection, claims, idempotency_key, dict(bill))


def _record_payment(
    invoice_or_bill: Literal["invoice", "bill"],
    target_id: UUID,
    body: PaymentCreate,
    request: Request,
    idempotency_key: str,
):
    db, claims = _context(request)
    table = "invoices" if invoice_or_bill == "invoice" else "supplier_bills"
    balance_view = "invoice_balance" if invoice_or_bill == "invoice" else "bill_balance"
    id_field = "invoice_id" if invoice_or_bill == "invoice" else "bill_id"
    payment_table = "payments_received" if invoice_or_bill == "invoice" else "payments_made"
    job_id = None
    with _transaction(db, claims, request, body.reason) as connection:
        target = connection.execute(
            f"SELECT target.job_id, target.currency, target.status, o.base_currency "
            f"FROM {table} target JOIN organizations o ON o.id = target.org_id "
            "WHERE target.org_id = %s AND target.id = %s FOR UPDATE OF target",
            (claims.org_id, target_id),
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail=f"{'Invoice' if invoice_or_bill == 'invoice' else 'Supplier bill'} not found.")
        if invoice_or_bill == "invoice" and target["status"] != "issued":
            raise HTTPException(status_code=409, detail="Payments can be recorded only on issued invoices.")
        if invoice_or_bill == "bill" and target["status"] == "void":
            raise HTTPException(status_code=409, detail="Payments cannot be recorded on a void bill.")
        if target["currency"] != body.currency:
            raise HTTPException(status_code=422, detail="Payment currency must match the invoice or bill.")
        if target["currency"] != target["base_currency"] and body.exchange_rate_to_base is None:
            raise HTTPException(status_code=422, detail="A locked exchange rate is required for foreign-currency payments.")
        replay = _idempotency_start(connection, claims, request, idempotency_key, body)
        if replay is not None:
            return replay
        balance = connection.execute(
            f"SELECT balance FROM {balance_view} WHERE org_id = %s AND {id_field} = %s",
            (claims.org_id, target_id),
        ).fetchone()
        if balance is None or body.amount > balance["balance"]:
            raise HTTPException(status_code=409, detail="Payment exceeds the outstanding balance.")
        if body.currency == target["base_currency"]:
            exchange_rate = 1
        else:
            exchange_rate = body.exchange_rate_to_base
        row = connection.execute(
            f"""
            INSERT INTO {payment_table}
                (org_id, {id_field}, currency, amount, exchange_rate_to_base, method, reference,
                 paid_at, recorded_by, reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()), %s, %s)
            RETURNING id, {id_field}, currency, amount, exchange_rate_to_base, amount_base, method, reference, paid_at
            """,
            (claims.org_id, target_id, body.currency, body.amount, exchange_rate, body.method,
             body.reference, body.paid_at, claims.user_id, body.reason),
        ).fetchone()
        if invoice_or_bill == "bill":
            balance_after = connection.execute(
                "SELECT balance FROM bill_balance WHERE org_id = %s AND bill_id = %s",
                (claims.org_id, target_id),
            ).fetchone()["balance"]
            bill_status = "paid" if balance_after == 0 else "part_paid"
            connection.execute(
                "UPDATE supplier_bills SET status = %s WHERE org_id = %s AND id = %s",
                (bill_status, claims.org_id, target_id),
            )
        job_id = target["job_id"]
        _invoice_status_sync(connection, claims.org_id, job_id)
        _outbox(connection, claims.org_id, f"{invoice_or_bill}.payment.recorded", "job", job_id, dict(row))
        return _created(connection, claims, idempotency_key, dict(row))


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def record_invoice_payment(
    invoice_id: UUID,
    body: PaymentCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    return _record_payment("invoice", invoice_id, body, request, idempotency_key)


@router.post("/supplier-bills/{bill_id}/payments", status_code=201)
def record_bill_payment(
    bill_id: UUID,
    body: PaymentCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    return _record_payment("bill", bill_id, body, request, idempotency_key)


@router.post("/reminders/{reminder_id}/snooze")
def snooze_reminder(reminder_id: UUID, body: SnoozeReminder, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        row = connection.execute(
            """
            UPDATE reminders SET status = 'snoozed', snoozed_until = %s
            WHERE org_id = %s AND id = %s AND status IN ('open', 'snoozed')
            RETURNING id, job_id, status, snoozed_until
            """,
            (body.until_at, claims.org_id, reminder_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Open reminder not found.")
        _outbox(connection, claims.org_id, "reminder.snoozed", "job", row["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/reminders/{reminder_id}/done")
def finish_reminder(reminder_id: UUID, body: WriteModel, request: Request):
    return _set_reminder_status(reminder_id, body, request, "done")


@router.post("/reminders/{reminder_id}/dismiss")
def dismiss_reminder(reminder_id: UUID, body: WriteModel, request: Request):
    return _set_reminder_status(reminder_id, body, request, "dismissed")


def _set_reminder_status(reminder_id: UUID, body: WriteModel, request: Request, status: str):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        row = connection.execute(
            """
            UPDATE reminders SET status = %s, resolved_at = now()
            WHERE org_id = %s AND id = %s AND status IN ('open', 'snoozed')
            RETURNING id, job_id, status, resolved_at
            """,
            (status, claims.org_id, reminder_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Open reminder not found.")
        _outbox(connection, claims.org_id, f"reminder.{status}", "job", row["job_id"], dict(row))
    return JSONResponse(content=json_safe(dict(row)))


@router.post("/reminders/evaluate")
def evaluate_reminders(request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, "Evaluate reminders") as connection:
        count = connection.execute(
            "SELECT evaluate_reminders(%s, now()) AS created_count",
            (claims.org_id,),
        ).fetchone()["created_count"]
    return {"created": count}


@router.get("/chat/proposals")
def list_proposals(
    request: Request,
    status: Literal["pending", "confirmed", "rejected", "expired", "failed"] = "pending",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    db, claims = _context(request)
    with _transaction(db, claims, request, None) as connection:
        rows = connection.execute(
            """
            SELECT id, job_id, action_type, summary, status, proposed_at, decided_at, result
            FROM chat_proposals
            WHERE org_id = %s AND status = %s
            ORDER BY proposed_at, id
            LIMIT %s OFFSET %s
            """,
            (claims.org_id, status, limit, offset),
        ).fetchall()
    return JSONResponse(content=json_safe({"items": [dict(row) for row in rows], "limit": limit, "offset": offset}))


@router.post("/chat/proposals/{proposal_id}/confirm")
def confirm_proposal(proposal_id: UUID, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, "Confirm chat proposal") as connection:
        proposal = connection.execute(
            "SELECT id, status, job_id FROM chat_proposals WHERE org_id = %s AND id = %s",
            (claims.org_id, proposal_id),
        ).fetchone()
        if proposal is None:
            raise HTTPException(status_code=404, detail="Chat proposal not found.")
        result = connection.execute(
            "SELECT apply_chat_proposal(%s, %s, %s) AS result",
            (claims.org_id, proposal_id, claims.user_id),
        ).fetchone()["result"]
        row = connection.execute(
            "SELECT status FROM chat_proposals WHERE org_id = %s AND id = %s",
            (claims.org_id, proposal_id),
        ).fetchone()
        if proposal["status"] == "pending":
            _outbox(connection, claims.org_id, "chat.proposal.confirmed", "job", proposal["job_id"], {"proposal_id": str(proposal_id)})
    return JSONResponse(content=json_safe({"id": proposal_id, "status": row["status"], "result": result}))


class ProposalReject(WriteModel):
    pass


@router.post("/chat/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: UUID, body: ProposalReject, request: Request):
    db, claims = _context(request)
    with _transaction(db, claims, request, body.reason) as connection:
        exists = connection.execute(
            "SELECT job_id, status FROM chat_proposals WHERE org_id = %s AND id = %s",
            (claims.org_id, proposal_id),
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Chat proposal not found.")
        if exists["status"] != "pending":
            raise HTTPException(status_code=409, detail="Only pending proposals can be rejected.")
        connection.execute(
            "SELECT reject_chat_proposal(%s, %s, %s, %s)",
            (claims.org_id, proposal_id, claims.user_id, body.reason),
        )
        _outbox(connection, claims.org_id, "chat.proposal.rejected", "job", exists["job_id"], {"proposal_id": str(proposal_id)})
    return {"id": str(proposal_id), "status": "rejected"}
