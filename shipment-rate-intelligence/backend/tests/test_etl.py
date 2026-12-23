from __future__ import annotations

import os
import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest

from backend.scripts.etl import run_etl
from backend.scripts.seed_demo_data import ORG_SLUG, seed_demo_data


def _connection_url() -> str:
    url = os.getenv("DATABASE_MIGRATION_URL")
    if not url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required for ETL tests")
    return url


def _seed_job() -> tuple[object, object]:
    suffix = uuid4().hex
    with psycopg.connect(_connection_url()) as connection:
        org_id = connection.execute(
            "INSERT INTO organizations (name, slug, base_currency) VALUES (%s, %s, 'PKR') RETURNING id",
            (f"ETL Fixture {suffix}", f"etl-{suffix[:28]}"),
        ).fetchone()[0]
        connection.execute("SELECT seed_default_charge_types(%s)", (org_id,))
        client_id = connection.execute(
            "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['client']) RETURNING id",
            (org_id, f"Fixture Client {suffix}"),
        ).fetchone()[0]
        shipper_id = connection.execute(
            "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['shipper']) RETURNING id",
            (org_id, f"Fixture Shipper {suffix}"),
        ).fetchone()[0]
        line_id = connection.execute(
            "INSERT INTO parties (org_id, name, party_types) VALUES (%s, %s, ARRAY['shipping_line']) RETURNING id",
            (org_id, f"Fixture Line {suffix}"),
        ).fetchone()[0]
        job_id = connection.execute(
            """
            INSERT INTO jobs (org_id, client_id, mode, direction, destination, operational_status)
            VALUES (%s, %s, 'sea', 'import', NULL, 'booked')
            RETURNING id
            """,
            (org_id, client_id),
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO job_parties (org_id, job_id, party_id, role) "
            "VALUES (%s, %s, %s, 'shipping_line')",
            (org_id, job_id, line_id),
        )
        connection.execute(
            "INSERT INTO containers (org_id, job_id, size_type) VALUES (%s, %s, '20')",
            (org_id, job_id),
        )
        charge_type_id = connection.execute(
            "SELECT id FROM charge_types WHERE org_id = %s AND code = 'OCEAN_FREIGHT'",
            (org_id,),
        ).fetchone()[0]
        for side, amount, currency in (("sell", 1000, "PKR"), ("buy", 400, "PKR"), ("buy", 10, "USD")):
            connection.execute(
                """
                INSERT INTO job_charges
                    (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
                VALUES (%s, %s, %s, %s, 1, %s, %s, %s, 'confirmed')
                """,
                (org_id, job_id, charge_type_id, side, amount, amount, currency),
            )

        invoice_id = connection.execute(
            """
            INSERT INTO invoices
                (org_id, job_id, client_id, invoice_number, status, currency, base_currency,
                 fx_rate, fx_source, fx_locked_at, subtotal, tax_total, total, snapshot)
            VALUES (%s, %s, %s, %s, 'issued', 'PKR', 'PKR', 1, 'identity', now(),
                    1000, 0, 1000, '{}'::jsonb)
            RETURNING id
            """,
            (org_id, job_id, client_id, f"ETL-{suffix[:12]}"),
        ).fetchone()[0]
        connection.execute(
            """
            INSERT INTO payments_received (org_id, invoice_id, currency, amount, method)
            VALUES (%s, %s, 'PKR', 250, 'bank_transfer')
            """,
            (org_id, invoice_id),
        )
        connection.execute(
            """
            INSERT INTO supplier_bills (org_id, job_id, supplier_id, bill_number, currency, amount)
            VALUES (%s, %s, %s, %s, 'PKR', 600)
            """,
            (org_id, job_id, shipper_id, f"ETL-BILL-{suffix[:12]}"),
        )
    return org_id, job_id


def test_etl_refresh_matches_sources_preserves_incomplete_profit_and_is_idempotent() -> None:
    org_id, job_id = _seed_job()
    url = _connection_url()

    first_counts = run_etl(url, orgs="all")
    with psycopg.connect(url) as connection:
        first_fact = connection.execute(
            """
            SELECT job_number, receivable_pkr, payable_pkr, paid_in_pkr, profit_pkr,
                   profit_is_complete, container_count, container_size
              FROM dw.fact_job_financials WHERE org_id = %s AND source_job_id = %s
            """,
            (org_id, job_id),
        ).fetchone()
        source_totals = connection.execute(
            "SELECT receivable_base, payable_base FROM job_outstanding WHERE org_id = %s AND job_id = %s",
            (org_id, job_id),
        ).fetchone()
        assert first_fact == (
            first_fact[0], source_totals[0], source_totals[1], 250, None, False, 1, "20"
        )
        assert connection.execute(
            "SELECT count(*) FROM dw.fact_job_financials WHERE org_id = %s",
            (org_id,),
        ).fetchone()[0] == 1
        assert connection.execute(
            """
            SELECT s.name, d.name
              FROM dw.fact_job_financials f
              JOIN dw.dim_shipper s ON s.org_id = f.org_id AND s.shipper_key = f.shipper_key
              JOIN dw.dim_destination d ON d.org_id = f.org_id AND d.destination_key = f.destination_key
             WHERE f.org_id = %s AND f.source_job_id = %s
            """,
            (org_id, job_id),
        ).fetchone() == ("Unknown", "Unknown")
        assert first_counts["fact_job_financials"] == connection.execute(
            "SELECT count(*) FROM jobs"
        ).fetchone()[0]
        source_org_totals = connection.execute(
            """
            SELECT sum(round(receivable_base, 2)), sum(round(payable_base, 2))
              FROM job_outstanding WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone()
        assert connection.execute(
            """
            SELECT sum(receivable_pkr), sum(payable_pkr)
              FROM dw.fact_job_financials WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone() == source_org_totals

    second_counts = run_etl(url, orgs="all")
    with psycopg.connect(url) as connection:
        second_fact = connection.execute(
            """
            SELECT job_number, receivable_pkr, payable_pkr, paid_in_pkr, profit_pkr,
                   profit_is_complete, container_count, container_size
              FROM dw.fact_job_financials WHERE org_id = %s AND source_job_id = %s
            """,
            (org_id, job_id),
        ).fetchone()
        assert second_fact == first_fact
        assert second_counts["fact_job_financials"] == first_counts["fact_job_financials"]
        assert connection.execute(
            "SELECT count(*) FROM dw.etl_runs WHERE status = 'succeeded'"
        ).fetchone()[0] >= 2


def test_etl_requires_org_filter() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "backend.scripts.etl"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "--orgs" in result.stderr
    assert "required" in result.stderr


def test_demo_seed_is_anonymized_consistent_and_idempotent() -> None:
    url = _connection_url()
    seed_demo_data(url)
    assert seed_demo_data(url) is False

    with psycopg.connect(url) as connection:
        org_id = connection.execute(
            "SELECT id FROM organizations WHERE slug = %s",
            (ORG_SLUG,),
        ).fetchone()[0]
        assert connection.execute(
            "SELECT count(*) FROM jobs WHERE org_id = %s",
            (org_id,),
        ).fetchone()[0] == 80
        assert connection.execute(
            """
            SELECT
              count(*) FILTER (WHERE party_types @> ARRAY['client']::text[]),
              count(*) FILTER (WHERE party_types @> ARRAY['shipper']::text[]),
              count(*) FILTER (WHERE party_types @> ARRAY['shipping_line']::text[])
              FROM parties WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone() == (8, 6, 3)
        assert connection.execute(
            """
            SELECT count(DISTINCT destination), count(DISTINCT operational_status)
              FROM jobs WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone() == (6, 6)
        assert connection.execute(
            """
            SELECT count(*) FILTER (WHERE currency = 'USD' AND exchange_rate_to_base IS NULL),
                   count(DISTINCT currency)
              FROM job_charges WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone() == (0, 2)
        assert connection.execute(
            """
            SELECT count(*) FROM invoice_balance
             WHERE org_id = %s AND paid > 0 AND balance > 0
            """,
            (org_id,),
        ).fetchone()[0] > 0
        assert connection.execute(
            """
            SELECT count(*)
              FROM invoices i
             WHERE i.org_id = %s AND i.status = 'issued' AND i.due_date < current_date
            """,
            (org_id,),
        ).fetchone()[0] > 0
        assert connection.execute(
            """
            SELECT count(*)
              FROM invoice_lines l JOIN job_charges c
                ON c.org_id = l.org_id AND c.id = l.job_charge_id
             WHERE l.org_id = %s AND l.amount <> c.amount_base
            """,
            (org_id,),
        ).fetchone()[0] == 0


def test_demo_etl_excludes_other_orgs_and_loads_only_referenced_dimensions() -> None:
    url = _connection_url()
    seed_demo_data(url)
    other_org_id, other_job_id = _seed_job()
    with psycopg.connect(url) as connection:
        demo_org_id = connection.execute(
            "SELECT id FROM organizations WHERE slug = %s OR name = %s",
            (ORG_SLUG, "Anonymized DW Demo"),
        ).fetchone()[0]

    counts = run_etl(url, orgs="demo")
    assert counts["fact_job_financials"] == 80
    assert counts["dim_client"] == 9
    assert counts["dim_shipper"] == 7
    assert counts["dim_shipping_line"] == 4
    with psycopg.connect(url) as connection:
        assert connection.execute(
            "SELECT count(*) FROM dw.fact_job_financials WHERE org_id = %s",
            (demo_org_id,),
        ).fetchone()[0] == 80
        assert connection.execute(
            "SELECT count(*) FROM dw.fact_job_financials WHERE org_id = %s OR source_job_id = %s",
            (other_org_id, other_job_id),
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT count(*) FROM dw.dim_client WHERE org_id = %s AND name = 'Unknown'",
            (demo_org_id,),
        ).fetchone()[0] == 1


def test_bi_reader_cannot_select_operational_tables() -> None:
    url = _connection_url()
    role_created = False
    with psycopg.connect(url, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = 'bi_reader'"
        ).fetchone()
        if not exists:
            connection.execute("CREATE ROLE bi_reader NOLOGIN")
            role_created = True
            connection.execute("REVOKE ALL ON SCHEMA public FROM bi_reader")
            connection.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM bi_reader")
            connection.execute("GRANT USAGE ON SCHEMA dw TO bi_reader")
            connection.execute("GRANT SELECT ON ALL TABLES IN SCHEMA dw TO bi_reader")

        try:
            for table in ("jobs", "users"):
                with psycopg.connect(url, autocommit=True) as reader:
                    reader.execute("SET ROLE bi_reader")
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):
                        reader.execute(f"SELECT 1 FROM public.{table} LIMIT 1")
        finally:
            if role_created:
                connection.execute("DROP OWNED BY bi_reader")
                connection.execute("DROP ROLE bi_reader")
