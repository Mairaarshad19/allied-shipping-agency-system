from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from backend.scripts.seed_demo_data import ORG_SLUG


TABLES_TO_REFRESH = (
    "dw.fact_job_timeline",
    "dw.fact_job_financials",
    "dw.dim_destination",
    "dw.dim_shipping_line",
    "dw.dim_shipper",
    "dw.dim_client",
    "dw.dim_date",
)


def _date_key(value: date) -> int:
    return int(value.strftime("%Y%m%d"))


def _money(value: Decimal | None) -> Decimal:
    return (value or Decimal("0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _insert_dimension(
    connection: psycopg.Connection[Any],
    table: str,
    key_column: str,
    org_id: Any,
    name: str,
    source_party_id: Any = None,
) -> int:
    if source_party_id is None:
        row = connection.execute(
            f"INSERT INTO {table} (org_id, name) VALUES (%s, %s) RETURNING {key_column}",
            (org_id, name),
        ).fetchone()
    else:
        row = connection.execute(
            f"INSERT INTO {table} (org_id, source_party_id, name) "
            f"VALUES (%s, %s, %s) RETURNING {key_column}",
            (org_id, source_party_id, name),
        ).fetchone()
    return row[0]


def _load_dimensions(
    connection: psycopg.Connection[Any],
    organizations: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
) -> tuple[dict[tuple[Any, date], int], dict[tuple[Any, Any], int], dict[tuple[Any, Any], int],
           dict[tuple[Any, Any], int], dict[tuple[Any, str], int]]:
    date_keys: dict[tuple[Any, date], int] = {}
    client_keys: dict[tuple[Any, Any], int] = {}
    shipper_keys: dict[tuple[Any, Any], int] = {}
    shipping_line_keys: dict[tuple[Any, Any], int] = {}
    destination_keys: dict[tuple[Any, str], int] = {}

    for organization in organizations:
        org_id = organization["id"]
        zone = ZoneInfo(organization["timezone"])
        client_keys[(org_id, None)] = _insert_dimension(
            connection, "dw.dim_client", "client_key", org_id, "Unknown"
        )
        shipper_keys[(org_id, None)] = _insert_dimension(
            connection, "dw.dim_shipper", "shipper_key", org_id, "Unknown"
        )
        shipping_line_keys[(org_id, None)] = _insert_dimension(
            connection, "dw.dim_shipping_line", "shipping_line_key", org_id, "Unknown"
        )

        org_jobs = [job for job in jobs if job["org_id"] == org_id]
        referenced_ids = {
            job[key]
            for job in org_jobs
            for key in ("client_id", "shipper_id", "shipping_line_id")
            if job[key] is not None
        }
        parties = {
            row[0]: row[1]
            for row in connection.execute(
                "SELECT id, name FROM public.parties WHERE org_id = %s AND id = ANY(%s)",
                (org_id, list(referenced_ids)),
            ).fetchall()
        } if referenced_ids else {}
        for party_id in {job["client_id"] for job in org_jobs if job["client_id"] is not None}:
            if party_id in parties:
                client_keys[(org_id, party_id)] = _insert_dimension(
                    connection, "dw.dim_client", "client_key", org_id, parties[party_id], party_id
                )
        for party_id in {job["shipper_id"] for job in org_jobs if job["shipper_id"] is not None}:
            if party_id in parties:
                shipper_keys[(org_id, party_id)] = _insert_dimension(
                    connection, "dw.dim_shipper", "shipper_key", org_id, parties[party_id], party_id
                )
        for party_id in {job["shipping_line_id"] for job in org_jobs if job["shipping_line_id"] is not None}:
            if party_id in parties:
                shipping_line_keys[(org_id, party_id)] = _insert_dimension(
                    connection, "dw.dim_shipping_line", "shipping_line_key", org_id,
                    parties[party_id], party_id
                )

        destination_names = {
            job["destination_name"] for job in org_jobs
        }
        destination_names.add("Unknown")
        for name in sorted(destination_names):
            destination_keys[(org_id, name)] = _insert_dimension(
                connection, "dw.dim_destination", "destination_key", org_id, name
            )

        dates = {
            job["created_at"].astimezone(zone).date() for job in org_jobs
        }
        for value in sorted(dates):
            date_key = _date_key(value)
            iso = value.isocalendar()
            connection.execute(
                """
                INSERT INTO dw.dim_date
                    (org_id, date_key, date, year, quarter, month, month_name, week, day_of_week)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (org_id, date_key, value, value.year, (value.month - 1) // 3 + 1,
                 value.month, value.strftime("%B"), iso.week, iso.weekday),
            )
            date_keys[(org_id, value)] = date_key

    return date_keys, client_keys, shipper_keys, shipping_line_keys, destination_keys


def _read_sources(
    connection: psycopg.Connection[Any],
    orgs: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if orgs == "all":
        organizations = connection.execute(
            "SELECT id, base_currency, timezone FROM public.organizations ORDER BY id"
        ).fetchall()
    elif orgs == "demo":
        organizations = connection.execute(
            "SELECT id, base_currency, timezone FROM public.organizations "
            "WHERE slug = %s OR name = %s ORDER BY id",
            (ORG_SLUG, "Anonymized DW Demo"),
        ).fetchall()
        if len(organizations) != 1:
            raise RuntimeError(
                "Expected exactly one demo organization (slug 'dw-demo-data' or name "
                "'Anonymized DW Demo'); run seed_demo_data.py first."
            )
    else:
        raise ValueError(f"Unsupported organization filter: {orgs}")

    org_records = [
        {"id": row[0], "base_currency": row[1].strip(), "timezone": row[2]}
        for row in organizations
    ]
    org_ids = [org["id"] for org in org_records]
    non_pkr = [org["id"] for org in org_records if org["base_currency"] != "PKR"]
    if non_pkr:
        raise ValueError(
            "DW columns are denominated in PKR; ETL requires every organization base_currency to be PKR. "
            f"Non-PKR organization IDs: {', '.join(map(str, non_pkr))}"
        )

    rows = connection.execute(
        """
        SELECT j.org_id, j.id, j.job_number, j.created_at, j.operational_status,
               j.client_id, client.name,
               coalesce(nullif(btrim(j.destination), ''),
                        nullif(btrim(consignee.name), ''),
                        nullif(btrim(j.destination_unlocode), ''),
                        'Unknown') AS destination_name,
               shipper.id AS shipper_id,
               shipping_line.id AS shipping_line_id,
               coalesce(container_data.container_count, 0) AS container_count,
               container_data.sizes,
               coalesce(outstanding.receivable_base, 0)::numeric(18,2) AS receivable_pkr,
               coalesce(outstanding.payable_base, 0)::numeric(18,2) AS payable_pkr,
               coalesce(paid.paid_in_pkr, 0)::numeric(18,2) AS paid_in_pkr,
               profit.profit_base,
               coalesce(profit.profit_incomplete, false) AS profit_incomplete
          FROM public.jobs j
          JOIN public.parties client ON client.org_id = j.org_id AND client.id = j.client_id
          LEFT JOIN LATERAL (
            SELECT p.id, p.name
              FROM public.job_parties jp JOIN public.parties p
                ON p.org_id = jp.org_id AND p.id = jp.party_id
             WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipper'
             ORDER BY p.id LIMIT 1
          ) shipper ON true
          LEFT JOIN LATERAL (
            SELECT p.id
              FROM public.job_parties jp JOIN public.parties p
                ON p.org_id = jp.org_id AND p.id = jp.party_id
             WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'shipping_line'
             ORDER BY p.id LIMIT 1
          ) shipping_line ON true
          LEFT JOIN LATERAL (
            SELECT p.name
              FROM public.job_parties jp JOIN public.parties p
                ON p.org_id = jp.org_id AND p.id = jp.party_id
             WHERE jp.org_id = j.org_id AND jp.job_id = j.id AND jp.role = 'consignee'
             ORDER BY p.id LIMIT 1
          ) consignee ON true
          LEFT JOIN LATERAL (
            SELECT count(*)::integer AS container_count,
                   array_agg(DISTINCT c.size_type ORDER BY c.size_type) AS sizes
              FROM public.containers c
             WHERE c.org_id = j.org_id AND c.job_id = j.id
          ) container_data ON true
          LEFT JOIN public.job_outstanding outstanding
            ON outstanding.org_id = j.org_id AND outstanding.job_id = j.id
          LEFT JOIN public.job_profit profit
            ON profit.org_id = j.org_id AND profit.job_id = j.id
          LEFT JOIN LATERAL (
            SELECT sum(p.amount_base) AS paid_in_pkr
              FROM public.payments_received p
              JOIN public.invoices i ON i.org_id = p.org_id AND i.id = p.invoice_id
             WHERE p.org_id = j.org_id AND i.job_id = j.id
          ) paid ON true
         WHERE j.org_id = ANY(%s)
         ORDER BY j.org_id, j.id
        """,
        (org_ids,),
    ).fetchall()
    job_records = [
        {
            "org_id": row[0], "source_job_id": row[1], "job_number": row[2], "created_at": row[3],
            "status_label": row[4], "client_id": row[5], "client_name": row[6],
            "destination_name": row[7], "shipper_id": row[8], "shipping_line_id": row[9],
            "container_count": row[10], "sizes": row[11] or [],
            "receivable_pkr": _money(row[12]), "payable_pkr": _money(row[13]),
            "paid_in_pkr": _money(row[14]), "profit_pkr": _money(row[15]),
            "profit_incomplete": row[16],
        }
        for row in rows
    ]
    return org_records, job_records


def _quality_checks(connection: psycopg.Connection[Any], org_ids: list[Any]) -> None:
    source_counts = dict(connection.execute(
        "SELECT org_id, count(*) FROM public.jobs WHERE org_id = ANY(%s) GROUP BY org_id",
        (org_ids,),
    ).fetchall())
    fact_counts = dict(connection.execute(
        "SELECT org_id, count(*) FROM dw.fact_job_financials WHERE org_id = ANY(%s) GROUP BY org_id",
        (org_ids,),
    ).fetchall())
    for org_id in set(source_counts) | set(fact_counts):
        if source_counts.get(org_id, 0) != fact_counts.get(org_id, 0):
            raise RuntimeError(
                f"job count mismatch for organization {org_id}: "
                f"source={source_counts.get(org_id, 0)} fact={fact_counts.get(org_id, 0)}"
            )

    source_totals = connection.execute(
        """
        SELECT org_id, sum(round(receivable_base, 2)), sum(round(payable_base, 2))
          FROM public.job_outstanding WHERE org_id = ANY(%s) GROUP BY org_id
        """,
        (org_ids,),
    ).fetchall()
    fact_totals = dict(
        (row[0], (row[1], row[2]))
        for row in connection.execute(
            """
            SELECT org_id, sum(receivable_pkr), sum(payable_pkr)
              FROM dw.fact_job_financials WHERE org_id = ANY(%s) GROUP BY org_id
            """,
            (org_ids,),
        ).fetchall()
    )
    for org_id, receivable, payable in source_totals:
        if fact_totals.get(org_id, (Decimal("0"), Decimal("0"))) != (receivable, payable):
            raise RuntimeError(
                f"financial total mismatch for organization {org_id}: "
                f"source=({receivable}, {payable}) fact={fact_totals.get(org_id)}"
            )

    negative_count = connection.execute(
        "SELECT count(*) FROM dw.fact_job_financials "
        "WHERE org_id = ANY(%s) AND container_count < 0",
        (org_ids,),
    ).fetchone()[0]
    invalid_dimensions = connection.execute(
        """
        SELECT count(*)
          FROM dw.fact_job_financials f
          LEFT JOIN dw.dim_date d ON d.org_id = f.org_id AND d.date_key = f.date_key
          LEFT JOIN dw.dim_client c ON c.org_id = f.org_id AND c.client_key = f.client_key
          LEFT JOIN dw.dim_shipper s ON s.org_id = f.org_id AND s.shipper_key = f.shipper_key
          LEFT JOIN dw.dim_shipping_line l ON l.org_id = f.org_id AND l.shipping_line_key = f.shipping_line_key
          LEFT JOIN dw.dim_destination x ON x.org_id = f.org_id AND x.destination_key = f.destination_key
         WHERE f.org_id = ANY(%s)
           AND (d.date_id IS NULL OR c.client_key IS NULL OR s.shipper_key IS NULL
            OR f.shipping_line_key IS NULL OR l.shipping_line_key IS NULL
            OR x.destination_key IS NULL)
        """,
        (org_ids,),
    ).fetchone()[0]
    if negative_count or invalid_dimensions:
        raise RuntimeError(
            f"data quality failure: negative_container_count={negative_count}, "
            f"invalid_dimension_keys={invalid_dimensions}"
        )


def run_etl(database_url: str | None = None, *, orgs: str) -> dict[str, int]:
    database_url = database_url or os.getenv("DATABASE_MIGRATION_URL")
    if not database_url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required to run the warehouse ETL")

    with psycopg.connect(database_url, autocommit=True) as connection:
        run_id = connection.execute(
            "INSERT INTO dw.etl_runs (status) VALUES ('running') RETURNING id"
        ).fetchone()[0]
        try:
            with connection.transaction():
                connection.execute(f"TRUNCATE {', '.join(TABLES_TO_REFRESH)} RESTART IDENTITY")
                organizations, jobs = _read_sources(connection, orgs)
                org_ids = [organization["id"] for organization in organizations]
                date_keys, client_keys, shipper_keys, shipping_line_keys, destination_keys = (
                    _load_dimensions(connection, organizations, jobs)
                )

                today_by_org = {
                    org["id"]: datetime.now(ZoneInfo(org["timezone"])).date()
                    for org in organizations
                }
                zones_by_org = {org["id"]: ZoneInfo(org["timezone"]) for org in organizations}
                for job in jobs:
                    org_id = job["org_id"]
                    created_date = job["created_at"].astimezone(zones_by_org[org_id]).date()
                    sizes = job["sizes"]
                    container_size = sizes[0] if len(sizes) == 1 else ("mixed" if sizes else None)
                    is_closed = job["status_label"] == "closed"
                    connection.execute(
                        """
                        INSERT INTO dw.fact_job_financials (
                            org_id, source_job_id, job_number, date_key, client_key, shipper_key,
                            shipping_line_key, destination_key, container_count, container_size,
                            status_label, is_closed, receivable_pkr, payable_pkr, paid_in_pkr,
                            profit_pkr, profit_is_complete
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            org_id, job["source_job_id"], job["job_number"],
                            date_keys[(org_id, created_date)],
                            client_keys.get((org_id, job["client_id"]), client_keys[(org_id, None)]),
                            shipper_keys.get((org_id, job["shipper_id"]), shipper_keys[(org_id, None)]),
                            shipping_line_keys.get(
                                (org_id, job["shipping_line_id"]),
                                shipping_line_keys[(org_id, None)],
                            ),
                            destination_keys[(org_id, job["destination_name"])],
                            job["container_count"], container_size, job["status_label"], is_closed,
                            job["receivable_pkr"], job["payable_pkr"], job["paid_in_pkr"],
                            None if job["profit_incomplete"] else job["profit_pkr"],
                            not job["profit_incomplete"],
                        ),
                    )
                    days_open = 0 if is_closed else max((today_by_org[org_id] - created_date).days, 0)
                    connection.execute(
                        """
                        INSERT INTO dw.fact_job_timeline (
                            org_id, source_job_id, created_date_key, closed_date_key,
                            days_open, days_to_close, status_label
                        ) VALUES (%s, %s, %s, NULL, %s, NULL, %s)
                        """,
                        (org_id, job["source_job_id"], date_keys[(org_id, created_date)],
                         days_open, job["status_label"]),
                    )

                _quality_checks(connection, org_ids)
                counts = {
                    table.split(".")[-1]: connection.execute(
                        f"SELECT count(*) FROM {table}"
                    ).fetchone()[0]
                    for table in (*reversed(TABLES_TO_REFRESH),)
                }
                counts["etl_runs"] = 1
                connection.execute(
                    "UPDATE dw.etl_runs SET finished_at = now(), rows_loaded = %s, status = 'succeeded' "
                    "WHERE id = %s",
                    (Jsonb(counts), run_id),
                )
            return counts
        except Exception as error:
            connection.execute(
                "UPDATE dw.etl_runs SET finished_at = now(), status = 'failed', error = %s WHERE id = %s",
                (str(error)[:2000], run_id),
            )
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the shipment warehouse.")
    parser.add_argument(
        "--orgs",
        required=True,
        choices=("demo", "all"),
        help="Organization scope: 'demo' loads the anonymized demo organization; 'all' loads every organization.",
    )
    arguments = parser.parse_args()
    print(json.dumps(run_etl(orgs=arguments.orgs), sort_keys=True))


if __name__ == "__main__":
    main()
