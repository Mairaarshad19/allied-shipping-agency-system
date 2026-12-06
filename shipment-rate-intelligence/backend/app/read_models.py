from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        return str(value)
    if isinstance(value, (UUID, date, datetime)):
        return value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def _rows(connection, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def dashboard(connection, org_id: UUID, limit: int, offset: int) -> dict[str, Any]:
    status_counts = _rows(
        connection,
        """
        SELECT operational_status, count(*) AS job_count
        FROM jobs
        WHERE org_id = %s AND deleted_at IS NULL
          AND operational_status NOT IN ('closed', 'cancelled')
        GROUP BY operational_status
        ORDER BY operational_status
        """,
        (org_id,),
    )
    attention_jobs = _rows(
        connection,
        """
        SELECT a.job_id, a.job_number, p.name AS client_name, a.open_reminder_count, a.highest_severity,
               a.latest_event_at, a.profit_incomplete,
               coalesce(next_reminder.message,
                   CASE
                     WHEN a.profit_incomplete THEN 'Profit is incomplete: a charge needs a rate.'
                     WHEN coalesce(o.receivable_base, 0) > 0 THEN 'A customer balance is still outstanding.'
                     ELSE 'A supplier balance is still outstanding.'
                   END) AS reason,
               coalesce(o.receivable_base, 0) AS receivable,
               coalesce(o.payable_base, 0) AS payable
        FROM job_attention a
        JOIN jobs j ON j.org_id = a.org_id AND j.id = a.job_id
        LEFT JOIN parties p ON p.org_id = j.org_id AND p.id = j.client_id
        LEFT JOIN job_outstanding o ON o.org_id = a.org_id AND o.job_id = a.job_id
        LEFT JOIN LATERAL (
            SELECT r.message FROM reminders r
            WHERE r.org_id = a.org_id AND r.job_id = a.job_id AND r.status = 'open'
            ORDER BY CASE r.severity WHEN 'urgent' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END,
                     r.due_at, r.id
            LIMIT 1
        ) next_reminder ON true
        WHERE a.org_id = %s
          AND (a.open_reminder_count > 0 OR a.profit_incomplete
               OR coalesce(o.receivable_base, 0) > 0 OR coalesce(o.payable_base, 0) > 0)
        ORDER BY a.open_reminder_count DESC, a.job_number
        LIMIT %s OFFSET %s
        """,
        (org_id, limit, offset),
    )
    attention_total = connection.execute(
        """
        SELECT count(*) AS total
        FROM job_attention a
        LEFT JOIN job_outstanding o ON o.org_id = a.org_id AND o.job_id = a.job_id
        WHERE a.org_id = %s
          AND (a.open_reminder_count > 0 OR a.profit_incomplete
               OR coalesce(o.receivable_base, 0) > 0 OR coalesce(o.payable_base, 0) > 0)
        """,
        (org_id,),
    ).fetchone()["total"]
    reminders = _rows(
        connection,
        """
        SELECT r.id, r.job_id, j.job_number, r.rule_code, r.message, r.severity,
               r.due_at, r.status, r.snoozed_until
        FROM reminders r
        JOIN jobs j ON j.org_id = r.org_id AND j.id = r.job_id
        WHERE r.org_id = %s AND r.status = 'open'
        ORDER BY r.due_at, CASE r.severity WHEN 'urgent' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, r.id
        LIMIT %s OFFSET %s
        """,
        (org_id, limit, offset),
    )
    missing_documents = _rows(
        connection,
        """
        SELECT job_id, job_number, document_type_id, code, name
        FROM job_missing_documents
        WHERE org_id = %s
        ORDER BY job_number, code
        LIMIT %s OFFSET %s
        """,
        (org_id, limit, offset),
    )
    missing_documents_total = connection.execute(
        "SELECT count(*) AS total FROM job_missing_documents WHERE org_id = %s",
        (org_id,),
    ).fetchone()["total"]
    open_reminders_total = connection.execute(
        "SELECT count(*) AS total FROM reminders WHERE org_id = %s AND status = 'open'",
        (org_id,),
    ).fetchone()["total"]
    financial = _rows(
        connection,
        """
        SELECT o.base_currency,
               coalesce((SELECT sum(receivable_base) FROM job_outstanding WHERE org_id = o.id), 0) AS receivable,
               coalesce((SELECT sum(payable_base) FROM job_outstanding WHERE org_id = o.id), 0) AS payable
        FROM organizations o
        WHERE o.id = %s
        """,
        (org_id,),
    )
    overdue_invoices = _rows(
        connection,
        """
        SELECT i.id, i.job_id, j.job_number, i.client_id, p.name AS client_name,
               i.invoice_number, i.currency, b.total, b.paid, b.balance, i.due_date
        FROM invoices i
        JOIN invoice_balance b ON b.org_id = i.org_id AND b.invoice_id = i.id
        JOIN jobs j ON j.org_id = i.org_id AND j.id = i.job_id
        LEFT JOIN parties p ON p.org_id = i.org_id AND p.id = i.client_id
        WHERE i.org_id = %s AND i.status = 'issued' AND i.due_date < current_date AND b.balance > 0
        ORDER BY i.due_date, i.invoice_number
        LIMIT %s OFFSET %s
        """,
        (org_id, limit, offset),
    )
    overdue_invoices_total = connection.execute(
        """
        SELECT count(*) AS total
        FROM invoices i
        JOIN invoice_balance b ON b.org_id = i.org_id AND b.invoice_id = i.id
        WHERE i.org_id = %s AND i.status = 'issued' AND i.due_date < current_date AND b.balance > 0
        """,
        (org_id,),
    ).fetchone()["total"]
    profits = _rows(
        connection,
        """
        SELECT p.job_id, j.job_number, party.name AS client_name, j.origin, j.destination,
               j.operational_status, j.financial_status,
               p.buy_total_base, p.sell_total_base, p.profit_base,
               p.margin_pct, p.charges_missing_rate, p.profit_incomplete, p.totals_by_currency
        FROM job_profit p
        JOIN jobs j ON j.org_id = p.org_id AND j.id = p.job_id
        LEFT JOIN parties party ON party.org_id = j.org_id AND party.id = j.client_id
        WHERE p.org_id = %s AND j.deleted_at IS NULL
        ORDER BY j.created_at DESC, j.id DESC
        LIMIT %s OFFSET %s
        """,
        (org_id, limit, offset),
    )
    return {
        "active_jobs_by_status": status_counts,
        "jobs_needing_attention": attention_jobs,
        "jobs_needing_attention_total": attention_total,
        "open_reminders": reminders,
        "open_reminders_total": open_reminders_total,
        "missing_documents": missing_documents,
        "missing_documents_total": missing_documents_total,
        "receivable_payable": {
            "currency": financial[0]["base_currency"] if financial else "PKR",
            "receivable": financial[0]["receivable"] if financial else Decimal(0),
            "payable": financial[0]["payable"] if financial else Decimal(0),
        },
        "overdue_invoices": overdue_invoices,
        "overdue_invoices_total": overdue_invoices_total,
        "job_profit": profits,
        "active_jobs_total": sum(int(row["job_count"]) for row in status_counts),
        "pagination": {"limit": limit, "offset": offset},
    }


def search_jobs(
    connection,
    org_id: UUID,
    query: str | None,
    operational_status: str | None,
    financial_status: str | None,
    client_id: UUID | None,
    limit: int,
    offset: int,
    container_no: str | None = None,
    client: str | None = None,
    destination: str | None = None,
    job_no: str | None = None,
) -> dict[str, Any]:
    rows = _rows(
        connection,
        """
        WITH matching AS (
            SELECT j.id, j.job_number, j.client_id, p.name AS client_name, o.base_currency,
                   j.origin, j.destination, j.pol, j.pod,
                   j.operational_status, j.financial_status, j.version,
                   CASE j.operational_status
                     WHEN 'in_transit' THEN 'In transit'
                     WHEN 'at_port' THEN 'At port'
                     WHEN 'closed' THEN 'Loaded'
                     ELSE initcap(replace(j.operational_status, '_', ' '))
                   END AS status_label,
                   shipper.name AS shipper_name,
                   CASE WHEN j.container_count IS NOT NULL AND j.container_size IS NOT NULL
                     THEN j.container_count::text || ' x ' || j.container_size
                     ELSE NULL
                   END AS size_summary,
                   vessel.vessel_name,
                   j.created_at,
                   eta.eta,
                   profit.profit_base, profit.profit_incomplete, profit.charges_missing_rate,
                   outstanding.receivable_base, outstanding.payable_base,
                   attention.open_reminder_count, attention.highest_severity,
                   attention.latest_event_at,
                   count(*) OVER () AS total_count
            FROM jobs j
            JOIN organizations o ON o.id = j.org_id
            LEFT JOIN parties p ON p.org_id = j.org_id AND p.id = j.client_id
            LEFT JOIN job_profit profit ON profit.org_id = j.org_id AND profit.job_id = j.id
            LEFT JOIN job_outstanding outstanding ON outstanding.org_id = j.org_id AND outstanding.job_id = j.id
            LEFT JOIN job_attention attention ON attention.org_id = j.org_id AND attention.job_id = j.id
            LEFT JOIN LATERAL (
                SELECT linked_shipper.name
                FROM job_parties jp
                JOIN parties linked_shipper ON linked_shipper.org_id = jp.org_id AND linked_shipper.id = jp.party_id
                WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipper'
                ORDER BY lower(linked_shipper.name), jp.party_id
                LIMIT 1
            ) shipper ON true
            LEFT JOIN LATERAL (
                SELECT v.vessel_name FROM voyages v
                WHERE v.org_id = j.org_id AND v.job_id = j.id
                ORDER BY v.created_at DESC, v.id DESC
                LIMIT 1
            ) vessel ON true
            LEFT JOIN LATERAL (
                SELECT max(v.eta) AS eta FROM voyages v
                WHERE v.org_id = j.org_id AND v.job_id = j.id
            ) eta ON true
            WHERE j.org_id = %s AND j.deleted_at IS NULL
              AND (%s::text IS NULL OR j.operational_status = %s)
              AND (%s::text IS NULL OR j.financial_status = %s)
              AND (%s::uuid IS NULL OR j.client_id = %s)
              AND (
                %s::text IS NULL
                OR lower(j.job_number) LIKE '%%' || lower(%s) || '%%'
                OR lower(coalesce(p.name, '')) LIKE '%%' || lower(%s) || '%%'
                OR EXISTS (
                    SELECT 1 FROM job_references r
                    WHERE r.org_id = j.org_id AND r.job_id = j.id
                      AND lower(r.reference_value) LIKE '%%' || lower(%s) || '%%'
                )
                OR EXISTS (
                    SELECT 1 FROM containers c
                    WHERE c.org_id = j.org_id AND c.job_id = j.id
                      AND lower(coalesce(c.container_number, '')) LIKE '%%' || lower(%s) || '%%'
                )
              )
              AND (%s::text IS NULL OR EXISTS (
                    SELECT 1 FROM containers c
                    WHERE c.org_id = j.org_id AND c.job_id = j.id
                      AND lower(coalesce(c.container_number, '')) LIKE '%%' || lower(%s) || '%%'
              ))
              AND (%s::text IS NULL OR lower(coalesce(p.name, '')) LIKE '%%' || lower(%s) || '%%')
              AND (%s::text IS NULL OR lower(coalesce(j.destination, '')) LIKE '%%' || lower(%s) || '%%')
              AND (%s::text IS NULL OR lower(j.job_number) LIKE '%%' || lower(%s) || '%%')
        )
        SELECT * FROM matching
        ORDER BY (operational_status IN ('closed', 'cancelled')) ASC, created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (
            org_id,
            operational_status, operational_status,
            financial_status, financial_status,
            client_id, client_id,
            query, query, query, query, query,
            container_no, container_no,
            client, client,
            destination, destination,
            job_no, job_no,
            limit, offset,
        ),
    )
    total = int(rows[0]["total_count"]) if rows else 0
    for row in rows:
        row.pop("total_count", None)
        row.pop("created_at", None)
        row["outstanding"] = {
            "receivable": row.pop("receivable_base"),
            "payable": row.pop("payable_base"),
        }
        row["attention_flags"] = {
            "open_reminder_count": row.pop("open_reminder_count"),
            "highest_severity": row.pop("highest_severity"),
            "latest_event_at": row.pop("latest_event_at"),
            "profit_incomplete": row.pop("profit_incomplete"),
            "charges_missing_rate": row.pop("charges_missing_rate"),
        }
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


def job_detail(connection, org_id: UUID, job_id: UUID) -> dict[str, Any] | None:
    job = connection.execute(
        """
        SELECT j.*, client.name AS client_name, carrier.name AS carrier_name,
               o.base_currency,
               shipper.name AS shipper_name,
               shipping_line.name AS shipping_line_name,
               vessel.vessel_name,
               CASE j.operational_status
                 WHEN 'in_transit' THEN 'In transit'
                 WHEN 'at_port' THEN 'At port'
                 WHEN 'closed' THEN 'Loaded'
                 ELSE initcap(replace(j.operational_status, '_', ' '))
               END AS status_label
        FROM jobs j
        LEFT JOIN parties client ON client.org_id = j.org_id AND client.id = j.client_id
        LEFT JOIN parties carrier ON carrier.org_id = j.org_id AND carrier.id = j.carrier_id
        LEFT JOIN LATERAL (
            SELECT p.name FROM job_parties jp
            JOIN parties p ON p.org_id = jp.org_id AND p.id = jp.party_id
            WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipper'
            ORDER BY lower(p.name), jp.party_id LIMIT 1
        ) shipper ON true
        LEFT JOIN LATERAL (
            SELECT p.name FROM job_parties jp
            JOIN parties p ON p.org_id = jp.org_id AND p.id = jp.party_id
            WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipping_line'
            ORDER BY lower(p.name), jp.party_id LIMIT 1
        ) shipping_line ON true
        LEFT JOIN LATERAL (
            SELECT v.vessel_name FROM voyages v
            WHERE v.org_id = j.org_id AND v.job_id = j.id
            ORDER BY v.created_at DESC, v.id DESC LIMIT 1
        ) vessel ON true
        JOIN organizations o ON o.id = j.org_id
        WHERE j.org_id = %s AND j.id = %s AND j.deleted_at IS NULL
        """,
        (org_id, job_id),
    ).fetchone()
    if job is None:
        return None

    result = dict(job)
    operations = connection.execute(
        """
        SELECT bl_status, gp_shared, bank_certificate_status
        FROM job_operations WHERE org_id = %s AND job_id = %s
        """,
        (org_id, job_id),
    ).fetchone()
    result["operations"] = dict(operations) if operations else {
        "bl_status": None,
        "gp_shared": False,
        "bank_certificate_status": None,
    }
    result["references"] = _rows(
        connection,
        "SELECT id, reference_type, reference_value, created_at FROM job_references "
        "WHERE org_id = %s AND job_id = %s ORDER BY created_at, id",
        (org_id, job_id),
    )
    result["containers"] = _rows(
        connection,
        "SELECT id, size_type, container_number, seal_number, is_planned, notes, created_at "
        "FROM containers WHERE org_id = %s AND job_id = %s ORDER BY created_at, id",
        (org_id, job_id),
    )
    result["voyages"] = _rows(
        connection,
        "SELECT id, carrier_id, vessel_name, voyage_number, pol, pod, etd, eta, atd, ata "
        "FROM voyages WHERE org_id = %s AND job_id = %s ORDER BY etd NULLS LAST, id",
        (org_id, job_id),
    )
    result["timeline"] = _rows(
        connection,
        """
        SELECT e.id, e.event_type, e.occurred_at, e.recorded_at, e.source, e.notes,
               e.container_id, e.voyage_id, e.corrects_event_id
        FROM current_events e WHERE e.org_id = %s AND e.job_id = %s
        ORDER BY e.occurred_at, e.recorded_at, e.id
        """,
        (org_id, job_id),
    )
    result["charges"] = _rows(
        connection,
        """
        SELECT c.id, c.side, c.description, c.quantity, c.unit_amount, c.amount, c.currency,
               c.tax_amount, c.exchange_rate_to_base, c.amount_base, c.status,
               c.rate_locked_at, c.version, ct.code AS charge_code, ct.name AS charge_name,
               p.name AS party_name,
               EXISTS (
                   SELECT 1 FROM invoice_lines l
                   WHERE l.org_id = c.org_id AND l.job_charge_id = c.id
               ) AS is_invoiced
        FROM job_charges c
        JOIN charge_types ct ON ct.org_id = c.org_id AND ct.id = c.charge_type_id
        LEFT JOIN parties p ON p.org_id = c.org_id AND p.id = c.party_id
        WHERE c.org_id = %s AND c.job_id = %s
        ORDER BY c.created_at, c.id
        """,
        (org_id, job_id),
    )
    result["profit"] = dict(connection.execute(
        """
        SELECT buy_total_base, sell_total_base, profit_base, margin_pct,
               buy_estimate_base, sell_estimate_base, buy_confirmed_base, sell_confirmed_base,
               confirmed_profit_base, charges_missing_rate, profit_incomplete, totals_by_currency
        FROM job_profit WHERE org_id = %s AND job_id = %s
        """,
        (org_id, job_id),
    ).fetchone())
    outstanding = connection.execute(
        "SELECT receivable_base, payable_base FROM job_outstanding WHERE org_id = %s AND job_id = %s",
        (org_id, job_id),
    ).fetchone()
    result["outstanding"] = dict(outstanding) if outstanding else {
        "receivable_base": Decimal(0),
        "payable_base": Decimal(0),
    }
    result["documents"] = _rows(
        connection,
        """
        SELECT d.id, d.title, d.document_type_id, dt.code AS document_code, dt.name AS document_name,
               d.container_id, d.voyage_id,
               coalesce(versions.items, '[]'::jsonb) AS versions
        FROM documents d
        JOIN document_types dt ON dt.org_id = d.org_id AND dt.id = d.document_type_id
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', v.id, 'version_no', v.version_no, 'filename', v.filename,
                    'mime', v.mime, 'size_bytes', v.size_bytes, 'sha256', v.sha256,
                    'status', v.status, 'uploaded_by', v.uploaded_by, 'notes', v.notes,
                    'created_at', v.created_at,
                    'forwards', coalesce(forwards.items, '[]'::jsonb)
                ) ORDER BY v.version_no
            ) AS items
            FROM document_versions v
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(to_jsonb(f) ORDER BY f.forwarded_at, f.id) AS items
                FROM document_forwards f WHERE f.org_id = v.org_id AND f.version_id = v.id
            ) forwards ON true
            WHERE v.org_id = d.org_id AND v.document_id = d.id
        ) versions ON true
        WHERE d.org_id = %s AND d.job_id = %s
        ORDER BY d.created_at, d.id
        """,
        (org_id, job_id),
    )
    result["missing_documents"] = _rows(
        connection,
        "SELECT document_type_id, code, name FROM job_missing_documents "
        "WHERE org_id = %s AND job_id = %s ORDER BY code",
        (org_id, job_id),
    )
    result["invoices"] = _rows(
        connection,
        """
        SELECT i.id, i.invoice_number, i.status, i.currency, i.base_currency, i.fx_rate,
               i.subtotal, i.tax_total, i.total, i.issue_date, i.due_date, i.client_id,
               b.paid, b.balance, i.revision_no,
               coalesce(lines.items, '[]'::jsonb) AS lines,
               coalesce(payments.items, '[]'::jsonb) AS payments
        FROM invoices i
        JOIN invoice_balance b ON b.org_id = i.org_id AND b.invoice_id = i.id
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(l) ORDER BY l.line_no) AS items
            FROM invoice_lines l WHERE l.org_id = i.org_id AND l.invoice_id = i.id
        ) lines ON true
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(p) ORDER BY p.paid_at, p.id) AS items
            FROM payments_received p WHERE p.org_id = i.org_id AND p.invoice_id = i.id
        ) payments ON true
        WHERE i.org_id = %s AND i.job_id = %s
        ORDER BY i.created_at, i.id
        """,
        (org_id, job_id),
    )
    result["supplier_bills"] = _rows(
        connection,
        """
        SELECT b.id, b.supplier_id, p.name AS supplier_name, b.bill_number, b.currency,
               b.amount, b.due_date, b.status, balance.paid, balance.balance,
               coalesce(lines.items, '[]'::jsonb) AS lines,
               coalesce(payments.items, '[]'::jsonb) AS payments
        FROM supplier_bills b
        JOIN bill_balance balance ON balance.org_id = b.org_id AND balance.bill_id = b.id
        LEFT JOIN parties p ON p.org_id = b.org_id AND p.id = b.supplier_id
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(l) ORDER BY l.id) AS items
            FROM supplier_bill_lines l WHERE l.org_id = b.org_id AND l.bill_id = b.id
        ) lines ON true
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(payment) ORDER BY payment.paid_at, payment.id) AS items
            FROM payments_made payment WHERE payment.org_id = b.org_id AND payment.bill_id = b.id
        ) payments ON true
        WHERE b.org_id = %s AND b.job_id = %s
        ORDER BY b.created_at, b.id
        """,
        (org_id, job_id),
    )
    result["open_reminders"] = _rows(
        connection,
        "SELECT id, rule_code, message, severity, due_at, status, snoozed_until "
        "FROM reminders WHERE org_id = %s AND job_id = %s AND status IN ('open', 'snoozed') "
        "ORDER BY due_at, id",
        (org_id, job_id),
    )
    result["next_actions"] = [
        {
            "reminder_id": reminder["id"],
            "code": reminder["rule_code"],
            "message": reminder["message"],
            "severity": reminder["severity"],
            "due_at": reminder["due_at"],
        }
        for reminder in result["open_reminders"]
        if reminder["status"] == "open"
    ]
    result["history"] = _rows(
        connection,
        """
        SELECT e.occurred_at, 'event'::text AS source, e.event_type AS action,
               e.id::text AS record_id, e.notes AS detail
        FROM shipment_events e
        WHERE e.org_id = %s AND e.job_id = %s
        UNION ALL
        SELECT a.created_at AS occurred_at, 'audit'::text AS source, a.action,
               a.id::text AS record_id, a.reason AS detail
        FROM audit_log a
        WHERE a.org_id = %s
          AND coalesce(a.entity_id, (a.after_data->>'job_id')::uuid,
                       (a.before_data->>'job_id')::uuid) = %s
          AND a.entity_type IN (
              'jobs','job_references','containers','voyages','job_charges','shipment_events',
              'documents','document_versions','document_forwards','invoices','invoice_lines',
              'supplier_bills','payments_received','payments_made'
          )
        ORDER BY occurred_at, record_id
        """,
        (org_id, job_id, org_id, job_id),
    )
    return result


def home_lists(connection, org_id: UUID) -> dict[str, Any]:
    active_jobs = _rows(
        connection,
        """
        SELECT j.id, j.job_number, client.name AS client_name, j.destination,
               operations.bl_status, operations.gp_shared, operations.bank_certificate_status
        FROM jobs j
        LEFT JOIN parties client ON client.org_id = j.org_id AND client.id = j.client_id
        LEFT JOIN job_operations operations ON operations.org_id = j.org_id AND operations.job_id = j.id
        WHERE j.org_id = %s AND j.deleted_at IS NULL
          AND j.operational_status NOT IN ('closed', 'cancelled')
        ORDER BY j.created_at DESC, j.id DESC
        """,
        (org_id,),
    )
    active_rows = [
        {key: row[key] for key in ("id", "job_number", "client_name", "destination")}
        for row in active_jobs
    ]
    documentation_rows = [
        {key: row[key] for key in ("id", "job_number", "client_name", "destination")}
        for row in active_jobs
        if row["bl_status"] != "bl_confirmed" or row["gp_shared"] is not True
    ]
    bank_rows = [
        {key: row[key] for key in ("id", "job_number", "client_name", "destination")}
        for row in active_jobs
        if row["bank_certificate_status"] != "delivered"
    ]
    return {
        "active_shipments": {"count": len(active_rows), "rows": active_rows},
        "pending_documentation": {"count": len(documentation_rows), "rows": documentation_rows},
        "pending_bank_certificates": {"count": len(bank_rows), "rows": bank_rows},
    }


def accounts_summary(connection, org_id: UUID) -> dict[str, Any]:
    totals = connection.execute(
        """
        SELECT coalesce(sum(outstanding.receivable_base), 0) AS total_receivable_pkr,
               coalesce(sum(outstanding.payable_base), 0) AS total_payable_pkr
        FROM jobs j
        LEFT JOIN job_outstanding outstanding
          ON outstanding.org_id = j.org_id AND outstanding.job_id = j.id
        WHERE j.org_id = %s AND j.deleted_at IS NULL
        """,
        (org_id,),
    ).fetchone()
    overdue = _rows(
        connection,
        """
        SELECT i.invoice_number, j.job_number, client.name AS client_name, i.due_date,
               CASE WHEN i.currency = o.base_currency THEN balance.balance
                    ELSE balance.balance * i.fx_rate END AS balance_pkr
        FROM invoices i
        JOIN jobs j ON j.org_id = i.org_id AND j.id = i.job_id
        JOIN organizations o ON o.id = i.org_id
        JOIN invoice_balance balance ON balance.org_id = i.org_id AND balance.invoice_id = i.id
        LEFT JOIN parties client ON client.org_id = i.org_id AND client.id = i.client_id
        WHERE i.org_id = %s AND i.status = 'issued' AND i.due_date IS NOT NULL
          AND i.due_date < (now() AT TIME ZONE o.timezone)::date
          AND balance.balance > 0 AND j.deleted_at IS NULL
        ORDER BY i.due_date, i.invoice_number
        """,
        (org_id,),
    )
    return {
        "total_receivable_pkr": totals["total_receivable_pkr"],
        "total_payable_pkr": totals["total_payable_pkr"],
        "overdue_invoices": {
            "count": len(overdue),
            "total_pkr": sum((row["balance_pkr"] for row in overdue), Decimal(0)),
            "rows": overdue,
        },
    }


def accounts_jobs(connection, org_id: UUID) -> list[dict[str, Any]]:
    rows = _rows(
        connection,
        """
        SELECT j.id, j.job_number, client.name AS client_name, j.destination,
               outstanding.payable_base AS payable_pkr,
               outstanding.receivable_base AS receivable_pkr,
               CASE WHEN profit.profit_incomplete THEN NULL ELSE profit.profit_base END AS profit_pkr,
               coalesce(profit.profit_incomplete, false) AS profit_incomplete
        FROM jobs j
        LEFT JOIN parties client ON client.org_id = j.org_id AND client.id = j.client_id
        LEFT JOIN job_outstanding outstanding
          ON outstanding.org_id = j.org_id AND outstanding.job_id = j.id
        LEFT JOIN job_profit profit ON profit.org_id = j.org_id AND profit.job_id = j.id
        WHERE j.org_id = %s AND j.deleted_at IS NULL
          AND j.operational_status NOT IN ('closed', 'cancelled')
        ORDER BY j.created_at DESC, j.id DESC
        """,
        (org_id,),
    )
    return rows


def account_job_detail(connection, org_id: UUID, job_id: UUID) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT j.id, j.job_number, client.name AS client_name, shipper.name AS shipper_name,
               CASE WHEN j.operational_status = 'closed' THEN 'Closed' ELSE 'Pending' END AS status,
               coalesce(outstanding.payable_base, 0) AS payable_pkr,
               coalesce(outstanding.receivable_base, 0) AS receivable_pkr,
               CASE WHEN profit.profit_incomplete THEN NULL ELSE coalesce(profit.profit_base, 0) END AS profit_pkr,
               coalesce(profit.profit_incomplete, false) AS profit_incomplete
        FROM jobs j
        LEFT JOIN parties client ON client.org_id = j.org_id AND client.id = j.client_id
        LEFT JOIN LATERAL (
            SELECT p.name FROM job_parties jp
            JOIN parties p ON p.org_id = jp.org_id AND p.id = jp.party_id
            WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipper'
            ORDER BY lower(p.name), jp.party_id LIMIT 1
        ) shipper ON true
        LEFT JOIN job_outstanding outstanding
          ON outstanding.org_id = j.org_id AND outstanding.job_id = j.id
        LEFT JOIN job_profit profit ON profit.org_id = j.org_id AND profit.job_id = j.id
        WHERE j.org_id = %s AND j.id = %s AND j.deleted_at IS NULL
        """,
        (org_id, job_id),
    ).fetchone()
    return dict(row) if row else None
