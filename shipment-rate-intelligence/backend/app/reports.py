"""Owner reports built from the authoritative finance and workflow views."""
import csv
import io
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .read_models import json_safe
from .write_routes import _context, _transaction

router = APIRouter(prefix="/reports", tags=["reports"])


def _owner(request: Request):
    db, claims = _context(request)
    if claims.role != "owner":
        raise HTTPException(status_code=403, detail="Owner access is required for financial reports.")
    return db, claims


def _filters(from_date: date, to_date: date):
    if from_date > to_date:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date.")


@router.get("")
def reports_summary(
    request: Request,
    from_date: date = Query(alias="from"),
    to_date: date = Query(alias="to"),
):
    _filters(from_date, to_date)
    db, claims = _owner(request)
    with _transaction(db, claims, request, None) as connection:
        base_currency = connection.execute("SELECT base_currency FROM organizations WHERE id=%s", (claims.org_id,)).fetchone()["base_currency"]
        margins = connection.execute(
            """
            SELECT j.id, j.job_number, j.created_at::date AS job_date,
                   coalesce(p.name, 'Unassigned') AS client_name, j.origin, j.destination,
                   j.carrier_id, jp.buy_total_base, jp.sell_total_base, jp.profit_base,
                   jp.margin_pct, jp.profit_incomplete
            FROM jobs j JOIN job_profit jp ON jp.org_id=j.org_id AND jp.job_id=j.id
            LEFT JOIN parties p ON p.org_id=j.org_id AND p.id=j.client_id
            WHERE j.org_id=%s AND j.deleted_at IS NULL
              AND j.created_at >= %s::date AND j.created_at < (%s::date + interval '1 day')
            ORDER BY j.created_at DESC, j.job_number
            """, (claims.org_id, from_date, to_date),
        ).fetchall()
        rates = connection.execute(
            """SELECT coalesce(p.name, 'Unassigned') AS client_name, j.origin, j.destination,
                      c.currency, c.side, date_trunc('month', c.created_at)::date AS month,
                      avg(c.unit_amount) AS average_rate, min(c.unit_amount) AS low_rate,
                      max(c.unit_amount) AS high_rate, count(*) AS observations
               FROM job_charges c JOIN jobs j ON j.org_id=c.org_id AND j.id=c.job_id
               LEFT JOIN parties p ON p.org_id=j.org_id AND p.id=j.client_id
               WHERE c.org_id=%s AND c.status <> 'void' AND j.deleted_at IS NULL
                 AND c.created_at >= %s::date AND c.created_at < (%s::date + interval '1 day')
               GROUP BY p.name, j.origin, j.destination, c.currency, c.side, date_trunc('month', c.created_at)
               ORDER BY month, client_name, j.origin, j.destination, c.currency, c.side""",
            (claims.org_id, from_date, to_date),
        ).fetchall()
        delays = connection.execute(
            """SELECT e.event_type, count(*) AS events,
                      round(avg(extract(epoch FROM (e.occurred_at - v.eta))/86400.0)::numeric, 2) AS avg_days_after_eta
               FROM current_events e JOIN voyages v ON v.org_id=e.org_id AND v.job_id=e.job_id
               JOIN jobs j ON j.org_id=e.org_id AND j.id=e.job_id
               WHERE e.org_id=%s AND j.deleted_at IS NULL AND v.eta IS NOT NULL
                 AND e.occurred_at >= %s::date AND e.occurred_at < (%s::date + interval '1 day')
                 AND e.event_type IN ('arrived','delivered')
               GROUP BY e.event_type ORDER BY e.event_type""",
            (claims.org_id, from_date, to_date),
        ).fetchall()
        outstanding = connection.execute(
            """SELECT coalesce(sum(receivable_base),0) AS receivables,
                      coalesce(sum(payable_base),0) AS payables,
                      count(*) FILTER (WHERE receivable_base > 0) AS receivable_jobs,
                      count(*) FILTER (WHERE payable_base > 0) AS payable_jobs
               FROM job_outstanding WHERE org_id=%s""", (claims.org_id,),
        ).fetchone()
    complete = [r for r in margins if not r["profit_incomplete"] and r["profit_base"] is not None]
    by_client: dict[str, dict] = {}
    for row in complete:
        item = by_client.setdefault(row["client_name"], {"client_name": row["client_name"], "jobs": 0, "profit": 0})
        item["jobs"] += 1
        item["profit"] += row["profit_base"]
    ranking = sorted(by_client.values(), key=lambda r: r["profit"], reverse=True)
    return JSONResponse(content=json_safe({
        "from": from_date, "to": to_date, "base_currency": base_currency,
        "summary": {
            "jobs": len(margins), "complete_jobs": len(complete),
            "incomplete_jobs": len(margins)-len(complete),
            "profit": sum((r["profit_base"] for r in complete), start=0),
            "receivables": outstanding["receivables"], "payables": outstanding["payables"],
            "receivable_jobs": outstanding["receivable_jobs"], "payable_jobs": outstanding["payable_jobs"],
        },
        "margins": margins, "client_ranking": ranking, "rate_shifts": rates, "delays": delays,
    }))


@router.get("/margins.csv")
def margins_csv(
    request: Request,
    from_date: date = Query(alias="from"),
    to_date: date = Query(alias="to"),
):
    _filters(from_date, to_date)
    db, claims = _owner(request)
    with _transaction(db, claims, request, None) as connection:
        rows = connection.execute(
            """SELECT j.job_number,j.created_at::date,coalesce(p.name,'Unassigned'),j.origin,j.destination,
                      jp.buy_total_base,jp.sell_total_base,jp.profit_base,jp.margin_pct,jp.profit_incomplete
               FROM jobs j JOIN job_profit jp ON jp.org_id=j.org_id AND jp.job_id=j.id
               LEFT JOIN parties p ON p.org_id=j.org_id AND p.id=j.client_id
               WHERE j.org_id=%s AND j.deleted_at IS NULL AND j.created_at >= %s::date
                 AND j.created_at < (%s::date + interval '1 day')
               ORDER BY j.created_at,j.job_number""", (claims.org_id, from_date, to_date),
        ).fetchall()
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["job_number", "job_date", "client", "origin", "destination", "buy_base", "sell_base", "profit_base", "margin_pct", "profit_incomplete"])
    for row in rows:
        writer.writerow(["" if v is None else v for v in row.values()])
    buffer.seek(0)
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="asa-margins-{from_date}-{to_date}.csv"'
    })
