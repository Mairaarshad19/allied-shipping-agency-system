import getpass
import os
import re
import sys

import psycopg
from argon2 import PasswordHasher, Type


def main() -> int:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    if not migration_url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required")

    organization_name = input("Organization name: ").strip()
    organization_slug = input("Organization slug (lowercase letters, numbers, hyphens): ").strip()
    owner_name = input("Owner full name: ").strip()
    owner_email = input("Owner email: ").strip().lower()
    password = getpass.getpass("Owner password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm owner password: ")

    if not organization_name or not owner_name or not owner_email:
        raise ValueError("Organization name, owner name, and email are required")
    if not re.fullmatch(r"[a-z0-9-]{2,40}", organization_slug):
        raise ValueError("Organization slug must contain 2-40 lowercase letters, numbers, or hyphens")
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    if password != confirmation:
        raise ValueError("Passwords do not match")

    password_hash = PasswordHasher(type=Type.ID).hash(password)
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO organizations (name, slug, base_currency)
                VALUES (%s, %s, 'PKR')
                RETURNING id
                """,
                (organization_name, organization_slug),
            )
            org_id = cursor.fetchone()[0]
            cursor.execute(
                """
                INSERT INTO users (org_id, email, password_hash, full_name, role)
                VALUES (%s, %s, %s, %s, 'owner')
                RETURNING id
                """,
                (org_id, owner_email, password_hash, owner_name),
            )
            user_id = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT
                    set_config('app.org_id', %s, true),
                    set_config('app.user_id', %s, true),
                    set_config('app.change_reason', %s, true)
                """,
                (str(org_id), str(user_id), "Initial workspace setup"),
            )
            for seed_function in (
                "seed_default_org_settings",
                "seed_default_milestones",
                "seed_default_charge_types",
                "seed_default_event_types",
                "seed_default_document_types",
                "seed_default_reminder_rules",
            ):
                cursor.execute(f"SELECT {seed_function}(%s)", (org_id,))

    print(f"Created owner {owner_email} ({user_id}) for organization {organization_name} ({org_id}).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
