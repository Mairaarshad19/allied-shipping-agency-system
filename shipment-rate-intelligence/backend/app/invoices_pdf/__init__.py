from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from html import escape
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..write_routes import _context, _transaction

router = APIRouter()


def _formatted(value: Decimal) -> str:
    return format(value, "f")


def _setting(settings: dict[str, object], key: str, placeholder: str) -> str:
    value = settings.get(key)
    if value is None or value == "":
        return placeholder
    return value if isinstance(value, str) else str(value)


def _paragraph(value: object, style) -> Paragraph:
    return Paragraph(escape(str(value)), style)


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: UUID, request: Request) -> Response:
    db, claims = _context(request)
    with _transaction(db, claims, request, None) as connection:
        invoice = connection.execute(
            """
            SELECT i.invoice_number, i.status, i.currency, i.base_currency, i.fx_rate,
                   i.fx_locked_at, i.subtotal, i.tax_total, i.total, i.issue_date, i.due_date,
                   i.snapshot,
                   p.name AS client_name, j.job_number, b.paid, b.balance
            FROM invoices i
            JOIN jobs j ON j.org_id = i.org_id AND j.id = i.job_id
            JOIN parties p ON p.org_id = i.org_id AND p.id = i.client_id
            JOIN invoice_balance b ON b.org_id = i.org_id AND b.invoice_id = i.id
            WHERE i.org_id = %s AND i.id = %s
            """,
            (claims.org_id, invoice_id),
        ).fetchone()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        if invoice["status"] != "issued":
            raise HTTPException(status_code=409, detail="Only issued invoices can be downloaded as PDF.")

        lines = connection.execute(
            """
            SELECT description, quantity, unit_price, amount, tax_amount, job_charge_id
            FROM invoice_lines
            WHERE org_id = %s AND invoice_id = %s
            ORDER BY line_no
            """,
            (claims.org_id, invoice_id),
        ).fetchall()
        references = connection.execute(
            """
            SELECT reference_type, reference_value
            FROM job_references
            WHERE org_id = %s AND job_id = (
                SELECT job_id FROM invoices WHERE org_id = %s AND id = %s
            )
            ORDER BY reference_type, reference_value
            """,
            (claims.org_id, claims.org_id, invoice_id),
        ).fetchall()
        payments = connection.execute(
            """
            SELECT amount, currency, method, reference, paid_at
            FROM payments_received
            WHERE org_id = %s AND invoice_id = %s
            ORDER BY paid_at, id
            """,
            (claims.org_id, invoice_id),
        ).fetchall()
        settings_rows = connection.execute(
            "SELECT key, value FROM org_settings WHERE org_id = %s",
            (claims.org_id,),
        ).fetchall()

    settings = {row["key"]: row["value"] for row in settings_rows}
    styles = getSampleStyleSheet()
    right = styles["Normal"].clone("Right")
    right.alignment = TA_RIGHT
    rows = [[
        _paragraph("Description", styles["BodyText"]),
        _paragraph("Quantity", right),
        _paragraph(f"Unit amount ({invoice['currency']})", right),
        _paragraph(f"Tax ({invoice['currency']})", right),
        _paragraph(f"Total ({invoice['currency']})", right),
    ]]
    for line in lines:
        line_total = line["amount"] + line["tax_amount"]
        rows.append([
            _paragraph(line["description"], styles["BodyText"]),
            _paragraph(_formatted(line["quantity"]), right),
            _paragraph(_formatted(line["unit_price"]), right),
            _paragraph(_formatted(line["tax_amount"]), right),
            _paragraph(_formatted(line_total), right),
        ])

    content = [
        _paragraph(_setting(settings, "invoice_company_name", "[Company name]"), styles["Title"]),
        _paragraph(_setting(settings, "invoice_address", "[Company address]"), styles["Normal"]),
        _paragraph(_setting(settings, "invoice_phone", "[Company phone]"), styles["Normal"]),
        Spacer(1, 8 * mm),
        _paragraph("INVOICE", styles["Heading1"]),
        _paragraph(f"Invoice number: {invoice['invoice_number']}", styles["Normal"]),
        _paragraph(f"Issue date: {invoice['issue_date'].isoformat()}", styles["Normal"]),
        _paragraph(
            f"Due date: {invoice['due_date'].isoformat() if invoice['due_date'] else '[Not set]'}",
            styles["Normal"],
        ),
        _paragraph(f"Client: {invoice['client_name']}", styles["Normal"]),
        _paragraph(f"Job number: {invoice['job_number']}", styles["Normal"]),
    ]
    content.append(_paragraph("Job references:", styles["Normal"]))
    content.extend(
        _paragraph(f"{row['reference_type']}: {row['reference_value']}", styles["Normal"])
        for row in references
    )
    content.extend([
        Spacer(1, 5 * mm),
        Table(rows, colWidths=(66 * mm, 22 * mm, 32 * mm, 25 * mm, 30 * mm), repeatRows=1),
        Spacer(1, 5 * mm),
        _paragraph(f"Subtotal: {_formatted(invoice['subtotal'])} {invoice['currency']}", right),
        _paragraph(f"Tax: {_formatted(invoice['tax_total'])} {invoice['currency']}", right),
        _paragraph(f"Total: {_formatted(invoice['total'])} {invoice['currency']}", right),
        _paragraph(f"Payments received: {_formatted(invoice['paid'])} {invoice['currency']}", right),
        _paragraph(f"Balance: {_formatted(invoice['balance'])} {invoice['currency']}", right),
    ])
    if invoice["currency"] != "PKR" and invoice["base_currency"] == "PKR" and invoice["fx_locked_at"] is not None:
        snapshot = invoice["snapshot"]
        locked_rates = {
            str(charge["id"]): Decimal(str(charge["exchange_rate_to_base"]))
            for charge in snapshot.get("charges", [])
            if charge.get("id") is not None and charge.get("exchange_rate_to_base") is not None
        } if isinstance(snapshot, dict) else {}
        if lines and all(
            line["job_charge_id"] is not None and str(line["job_charge_id"]) in locked_rates
            for line in lines
        ):
            pkr_total = sum(
                (
                    (line["amount"] + line["tax_amount"]) * locked_rates[str(line["job_charge_id"])]
                    for line in lines
                ),
                Decimal(0),
            )
        else:
            pkr_total = invoice["total"] * invoice["fx_rate"]
        pkr_total = pkr_total.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        content.append(_paragraph(f"PKR equivalent: {_formatted(pkr_total)} PKR", right))

    if payments:
        content.extend([Spacer(1, 4 * mm), _paragraph("Payment details", styles["Heading2"])])
        for payment in payments:
            details = f"{_formatted(payment['amount'])} {payment['currency']} - {payment['method']}"
            if payment["reference"]:
                details += f" ({payment['reference']})"
            content.append(_paragraph(details, styles["Normal"]))

    content.extend([
        Spacer(1, 8 * mm),
        _paragraph(_setting(settings, "invoice_bank_details", "[Bank details]"), styles["Normal"]),
        Spacer(1, 4 * mm),
        _paragraph(_setting(settings, "invoice_footer", "[Invoice footer]"), styles["Normal"]),
    ])

    pdf = BytesIO()
    document = SimpleDocTemplate(
        pdf,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        pageCompression=0,
    )
    document.build(content)
    return Response(content=pdf.getvalue(), media_type="application/pdf")
