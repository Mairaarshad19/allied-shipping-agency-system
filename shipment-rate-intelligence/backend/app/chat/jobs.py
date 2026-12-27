"""Read-only job lookup for the chat. All queries are scoped to the caller's organization."""
from typing import Any
from uuid import UUID

from .validation import JobFacts

MAX_MATCHES = 5


def find_jobs(connection, org_id: UUID, query: str) -> list[dict[str, Any]]:
    """Find jobs by job number, legacy booking id (any reference), container number or client name.

    Tiers are tried in order and the first tier with a hit wins, so an exact job number
    is never mixed with fuzzy client-name matches.
    """
    q = query.strip()
    if not q:
        return []
    tiers = (
        ("SELECT j.id FROM jobs j WHERE j.org_id = %s AND j.deleted_at IS NULL AND lower(j.job_number) = lower(%s)", (org_id, q)),
        ("SELECT DISTINCT r.job_id AS id FROM job_references r JOIN jobs j ON j.org_id = r.org_id AND j.id = r.job_id "
         "WHERE r.org_id = %s AND j.deleted_at IS NULL AND lower(r.reference_value) = lower(%s)", (org_id, q)),
        ("SELECT DISTINCT c.job_id AS id FROM containers c JOIN jobs j ON j.org_id = c.org_id AND j.id = c.job_id "
         "WHERE c.org_id = %s AND j.deleted_at IS NULL AND c.container_number = upper(%s)", (org_id, q)),
        ("SELECT j.id FROM jobs j JOIN parties p ON p.org_id = j.org_id AND p.id = j.client_id "
         "WHERE j.org_id = %s AND j.deleted_at IS NULL AND position(lower(%s) in lower(p.name)) > 0", (org_id, q)),
    )
    for sql, params in tiers:
        ids = [row["id"] for row in connection.execute(sql + " LIMIT 50", params).fetchall()]
        if ids:
            rows = connection.execute(
                "SELECT j.id, j.job_number, p.name AS client_name FROM jobs j "
                "LEFT JOIN parties p ON p.org_id = j.org_id AND p.id = j.client_id "
                "WHERE j.org_id = %s AND j.id = ANY(%s) ORDER BY j.job_number LIMIT %s",
                (org_id, ids, MAX_MATCHES + 1),
            ).fetchall()
            return [dict(row) for row in rows]
    return []


def load_job(connection, org_id: UUID, job_id: UUID) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT id, job_number FROM jobs WHERE org_id = %s AND id = %s AND deleted_at IS NULL",
        (org_id, job_id),
    ).fetchone()
    return dict(row) if row else None


def open_items(connection, org_id: UUID, job_id: UUID) -> dict[str, list[str]]:
    """What is still open on the job: open reminders and missing documents."""
    reminders = connection.execute(
        "SELECT message FROM reminders WHERE org_id = %s AND job_id = %s AND status = 'open' "
        "ORDER BY due_at, id LIMIT 10",
        (org_id, job_id),
    ).fetchall()
    documents = connection.execute(
        "SELECT name FROM job_missing_documents WHERE org_id = %s AND job_id = %s ORDER BY code LIMIT 20",
        (org_id, job_id),
    ).fetchall()
    return {"open_reminders": [r["message"] for r in reminders], "missing_documents": [d["name"] for d in documents]}


def job_facts(connection, org_id: UUID, job: dict[str, Any]) -> JobFacts:
    org = connection.execute("SELECT timezone FROM organizations WHERE id = %s", (org_id,)).fetchone()
    types = connection.execute(
        "SELECT code, name FROM event_types WHERE org_id = %s AND is_active", (org_id,)
    ).fetchall()
    containers = connection.execute(
        "SELECT id, container_number FROM containers WHERE org_id = %s AND job_id = %s ORDER BY created_at, id",
        (org_id, job["id"]),
    ).fetchall()
    voyages = connection.execute(
        "SELECT id, eta, vessel_name AS label FROM voyages WHERE org_id = %s AND job_id = %s ORDER BY created_at, id",
        (org_id, job["id"]),
    ).fetchall()
    codes = connection.execute("SELECT code FROM charge_types WHERE org_id=%s AND is_active ORDER BY code", (org_id,)).fetchall()
    invoices = connection.execute("""SELECT i.id,i.currency,i.invoice_number AS label,o.base_currency FROM invoices i
        JOIN organizations o ON o.id=i.org_id WHERE i.org_id=%s AND i.job_id=%s AND i.status='issued'""", (org_id, job["id"])).fetchall()
    bills = connection.execute("""SELECT b.id,b.currency,b.bill_number AS label,o.base_currency FROM supplier_bills b
        JOIN organizations o ON o.id=b.org_id WHERE b.org_id=%s AND b.job_id=%s AND b.status<>'void'""", (org_id, job["id"])).fetchall()
    return JobFacts(
        job_number=job["job_number"],
        org_timezone=org["timezone"] if org else "UTC",
        event_types={t["code"]: t["name"] for t in types},
        containers=[dict(c) for c in containers],
        voyages=[dict(v) for v in voyages],
        charge_codes=tuple(r["code"] for r in codes),
        invoices=tuple(dict(r) for r in invoices), bills=tuple(dict(r) for r in bills),
    )
