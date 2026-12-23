from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

import psycopg


ORG_SLUG = "dw-demo-data"


def seed_demo_data(database_url: str | None = None) -> bool:
    database_url = database_url or os.getenv("DATABASE_MIGRATION_URL")
    if not database_url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required to seed demo data")

    with psycopg.connect(database_url) as connection:
        existing = connection.execute(
            "SELECT id FROM public.organizations WHERE slug = %s",
            (ORG_SLUG,),
        ).fetchone()
        if existing:
            print("Demo organization already exists; skipping.")
            return False

        org_id = connection.execute(
            """
            INSERT INTO public.organizations (name, slug, base_currency, job_prefix, invoice_prefix)
            VALUES ('Anonymized DW Demo', %s, 'PKR', 'DEMO', 'DINV')
            RETURNING id
            """,
            (ORG_SLUG,),
        ).fetchone()[0]
        connection.execute("SELECT set_config('app.org_id', %s, true)", (str(org_id),))
        connection.execute("SELECT seed_default_org_settings(%s)", (org_id,))
        connection.execute("SELECT seed_default_charge_types(%s)", (org_id,))
        connection.execute("SELECT seed_default_reminder_rules(%s)", (org_id,))
        connection.execute(
            """
            INSERT INTO public.exchange_rates (base, quote, rate, source, fetched_at)
            VALUES ('PKR', 'USD', 280, 'manual', now())
            """
        )

        clients = [
            _insert_party(connection, org_id, "client", f"Demo Client {index:02d}")
            for index in range(1, 9)
        ]
        shippers = [
            _insert_party(connection, org_id, "shipper", f"Demo Shipper {index:02d}")
            for index in range(1, 7)
        ]
        shipping_lines = [
            _insert_party(connection, org_id, "shipping_line", f"Demo Line {index:02d}")
            for index in range(1, 4)
        ]
        destinations = [f"Fictional Port {index:02d}" for index in range(1, 7)]
        charge_type_id = connection.execute(
            "SELECT id FROM public.charge_types WHERE org_id = %s AND code = 'OCEAN_FREIGHT'",
            (org_id,),
        ).fetchone()[0]
        statuses = ("new", "booked", "in_transit", "arrived", "delivered", "closed")
        now = datetime.now(timezone.utc)

        for index in range(80):
            created_at = now - timedelta(days=364 - (index * 364 // 79))
            destination = destinations[index % len(destinations)]
            client_id = clients[index % len(clients)]
            shipper_id = shippers[index % len(shippers)]
            line_id = shipping_lines[index % len(shipping_lines)]
            status = statuses[index % len(statuses)]
            job_id = connection.execute(
                """
                INSERT INTO public.jobs
                    (org_id, client_id, mode, direction, origin, destination,
                     operational_status, created_at)
                VALUES (%s, %s, 'sea', %s, 'Fictional Origin', %s, %s, %s)
                RETURNING id
                """,
                (org_id, client_id, "import" if index % 2 == 0 else "export",
                 destination, status, created_at),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO public.job_parties (org_id, job_id, party_id, role) "
                "VALUES (%s, %s, %s, 'shipper'), (%s, %s, %s, 'shipping_line')",
                (org_id, job_id, shipper_id, org_id, job_id, line_id),
            )

            container_count = index % 3 + 1
            size_type = ("20", "40", "40HC")[index % 3]
            with connection.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO public.containers (org_id, job_id, size_type) VALUES (%s, %s, %s)",
                    [(org_id, job_id, size_type)] * container_count,
                )
            sell_currency = "USD" if index % 3 == 0 else "PKR"
            buy_currency = "USD" if index % 4 == 0 else "PKR"
            sell_amount = 100000 + index * 100
            buy_amount = 60000 + index * 75
            sell_charge_id = _insert_charge(
                connection, org_id, job_id, charge_type_id, "sell", sell_amount, sell_currency
            )
            buy_charge_id = _insert_charge(
                connection, org_id, job_id, charge_type_id, "buy", buy_amount, buy_currency
            )
            sell_amount_pkr = connection.execute(
                "SELECT amount_base FROM public.job_charges WHERE org_id = %s AND id = %s",
                (org_id, sell_charge_id),
            ).fetchone()[0]
            buy_amount_pkr = connection.execute(
                "SELECT amount_base FROM public.job_charges WHERE org_id = %s AND id = %s",
                (org_id, buy_charge_id),
            ).fetchone()[0]
            if sell_amount_pkr is None or buy_amount_pkr is None:
                raise RuntimeError(f"Demo job {index + 1} has a charge without a locked PKR rate")

            if index % 3 == 0:
                _issue_invoice(
                    connection, org_id, job_id, client_id, sell_charge_id, sell_amount_pkr,
                    created_at.date(), partial_payment=index % 2 == 0,
                    overdue=index % 4 == 0,
                )
            if index % 4 == 0:
                _create_supplier_bill(
                    connection, org_id, job_id, shipper_id, buy_charge_id, buy_amount_pkr, index
                )
    print("Created anonymized DW demo organization with 80 jobs.")
    return True


def _insert_party(connection: psycopg.Connection, org_id: object, party_type: str, name: str) -> object:
    return connection.execute(
        "INSERT INTO public.parties (org_id, name, party_types) VALUES (%s, %s, %s) RETURNING id",
        (org_id, name, [party_type]),
    ).fetchone()[0]


def _insert_charge(
    connection: psycopg.Connection,
    org_id: object,
    job_id: object,
    charge_type_id: object,
    side: str,
    amount: int,
    currency: str,
) -> object:
    charge_id = connection.execute(
        """
        INSERT INTO public.job_charges
            (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount,
             currency, status)
        VALUES (%s, %s, %s, %s, 1, %s, %s, %s, 'confirmed')
        RETURNING id
        """,
        (org_id, job_id, charge_type_id, side, amount, amount, currency),
    ).fetchone()[0]
    if currency != "PKR":
        locked = connection.execute(
            "SELECT public.lock_charge_exchange_rate(%s)",
            (charge_id,),
        ).fetchone()[0]
        if not locked:
            raise RuntimeError(f"Could not lock a demo exchange rate for charge {charge_id}")
    return charge_id


def _issue_invoice(
    connection: psycopg.Connection,
    org_id: object,
    job_id: object,
    client_id: object,
    charge_id: object,
    amount: int,
    created_date: date,
    partial_payment: bool,
    overdue: bool,
) -> None:
    invoice_id = connection.execute(
        """
        INSERT INTO public.invoices
            (org_id, job_id, client_id, invoice_number, status, currency, base_currency,
             fx_rate, fx_source, fx_locked_at, subtotal, tax_total, total,
             issue_date, due_date, snapshot)
        VALUES (%s, %s, %s, '', 'draft', 'PKR', 'PKR', 1, 'identity', now(),
                0, 0, 0, %s, %s, '{}'::jsonb)
        RETURNING id
        """,
        (
            org_id, job_id, client_id, created_date,
            created_date - timedelta(days=1) if overdue else created_date + timedelta(days=30),
        ),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO public.invoice_lines
            (org_id, invoice_id, line_no, description, quantity, unit_price, amount, job_charge_id)
        VALUES (%s, %s, 1, 'Fictional freight service', 1, %s, %s, %s)
        """,
        (org_id, invoice_id, amount, amount, charge_id),
    )
    connection.execute(
        "UPDATE public.invoices SET status = 'issued', issue_date = %s WHERE org_id = %s AND id = %s",
        (created_date, org_id, invoice_id),
    )
    if partial_payment:
        connection.execute(
            """
            INSERT INTO public.payments_received
                (org_id, invoice_id, currency, amount, method, reference, paid_at)
            VALUES (%s, %s, 'PKR', %s, 'bank_transfer', 'DEMO-PAYMENT', now())
            """,
            (org_id, invoice_id, amount // 4),
        )


def _create_supplier_bill(
    connection: psycopg.Connection,
    org_id: object,
    job_id: object,
    supplier_id: object,
    charge_id: object,
    amount: int,
    index: int,
) -> None:
    bill_id = connection.execute(
        """
        INSERT INTO public.supplier_bills (org_id, job_id, supplier_id, bill_number, currency)
        VALUES (%s, %s, %s, %s, 'PKR')
        RETURNING id
        """,
        (org_id, job_id, supplier_id, f"DEMO-BILL-{index + 1:04d}"),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO public.supplier_bill_lines (org_id, bill_id, job_charge_id, description, quantity, unit_price)
        VALUES (%s, %s, %s, 'Fictional supplier service', 1, %s)
        """,
        (org_id, bill_id, charge_id, amount),
    )


if __name__ == "__main__":
    seed_demo_data()
