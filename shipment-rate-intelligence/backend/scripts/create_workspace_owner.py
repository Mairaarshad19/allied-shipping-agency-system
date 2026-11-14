"""Add a full-access owner account to an existing workspace."""
import getpass
import os
import re
import sys

import psycopg
from argon2 import PasswordHasher, Type


def main() -> int:
    url = os.getenv("DATABASE_MIGRATION_URL")
    if not url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required")
    slug = input("Existing organization slug: ").strip()
    name = input("Owner full name: ").strip()
    email = input("Owner email: ").strip().lower()
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if not re.fullmatch(r"[a-z0-9-]{2,40}", slug):
        raise ValueError("Organization slug must contain 2-40 lowercase letters, numbers, or hyphens")
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("A full name and valid email are required")
    if len(password) < 12 or password != confirmation:
        raise ValueError("Passwords must match and contain at least 12 characters")
    hashed = PasswordHasher(type=Type.ID).hash(password)
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM organizations WHERE slug=%s", (slug,))
        org = cur.fetchone()
        if org is None:
            raise ValueError("Organization not found")
        cur.execute(
            "INSERT INTO users (org_id,email,password_hash,full_name,role) VALUES (%s,%s,%s,%s,'owner') RETURNING id",
            (org[0], email, hashed, name),
        )
        print(f"Created owner login {email} for workspace {slug}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
