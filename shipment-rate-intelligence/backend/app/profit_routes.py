"""Phase 5 step 1: read-only job profit report (JSON list and CSV export).

Reads the existing job_profit view. No migration, no new view.
A job with any non-void charge missing an exchange rate is reported as
profit_incomplete = true and its profit figures are returned as null, never 0.
"""

import csv
import io

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from .read_models import json_safe

router = APIRouter()

MAX_EXPORT_ROWS = 5000
PROFIT_FIELDS = ("buy_total_base", "sell_total_base", "profit_base", "margin_pct", "confirmed_profit_base")
CSV_HEADER = [
    "job_number",
    "buy_total_base",
    "sell_total_base",
    "profit_base",
    "margin_pct",
    "confirmed_profit_base",
    "profit_incomplete",
    "charges_missing_rate",
]

REPORT_SQL = """
SELECT j.id AS job_id,
       j.job_number,
       p.buy_total_base,
       p.sell_total_base,
       p.profit_base,
       p.margin_pct,
       p.confirmed_profit_base,
       p.profit_incomplete,
       p.charges_missing_rate
  FROM job_profit p
  JOIN jobs j ON j.org_id = p.org_id AND j.id = p.job_id
 WHERE p.org_id = %s
   AND (%s::boolean IS NULL OR p.profit_incomplete = %s::boolean)
 ORDER BY j.job_number, j.id
 LIMIT %s OFFSET %s
"""


def _context(request: Request):
    return request.app.state.database, request.state.session


def _shape(row: dict) -> dict:
    """Null out money figures for incomplete jobs so they can never read as zero profit."""
    out = dict(row)
    if out["profit_incomplete"]:
        for field in PROFIT_FIELDS:
            out[field] = None
    return out


def _fetch(db, claims, incomplete: bool | None, limit: int, offset: int) -> list[dict]:
    with db.transaction(org_id=claims.org_id, user_id=claims.user_id) as connection:
        rows = connection.execute(
            REPORT_SQL, (claims.org_id, incomplete, incomplete, limit, offset)
        ).fetchall()
    return [_shape(dict(row)) for row in rows]


@router.get("/reports/job-profit")
def job_profit_report(
    request: Request,
    incomplete: bool | None = Query(default=None, description="true = only incomplete, false = only complete"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    db, claims = _context(request)
    items = _fetch(db, claims, incomplete, limit, offset)
    return JSONResponse(content=json_safe({"items": items, "limit": limit, "offset": offset}))


@router.get("/reports/job-profit.csv")
def job_profit_csv(
    request: Request,
    incomplete: bool | None = Query(default=None),
):
    db, claims = _context(request)
    items = _fetch(db, claims, incomplete, MAX_EXPORT_ROWS + 1, 0)
    truncated = len(items) > MAX_EXPORT_ROWS
    items = items[:MAX_EXPORT_ROWS]

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_HEADER)
    for item in items:
        data = json_safe(item)
        writer.writerow(
            [
                data["job_number"],
                data["buy_total_base"] or "",
                data["sell_total_base"] or "",
                data["profit_base"] or "",
                data["margin_pct"] or "",
                data["confirmed_profit_base"] or "",
                "true" if data["profit_incomplete"] else "false",
                data["charges_missing_rate"],
            ]
        )
    headers = {"Content-Disposition": 'attachment; filename="job-profit.csv"'}
    if truncated:
        headers["X-Export-Truncated"] = "true"
    return Response(content=buffer.getvalue(), media_type="text/csv", headers=headers)
