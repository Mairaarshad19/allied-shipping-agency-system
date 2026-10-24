import getpass
import os
import sys

import psycopg
from argon2 import PasswordHasher, Type


def main() -> int:
    migration_url = os.getenv("DATABASE_MIGRATION_URL")
    if not migration_url:
        raise RuntimeError("DATABASE_MIGRATION_URL is required")

    email = input("User email: ").strip().lower()
    password = getpass.getpass("New password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm new password: ")

    if not email:
        raise ValueError("Email is required")
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")
    if password != confirmation:
        raise ValueError("Passwords do not match")

    password_hash = PasswordHasher(type=Type.ID).hash(password)
    with psycopg.connect(migration_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, org_id FROM users WHERE email = %s FOR UPDATE",
                (email,),
            )
            user = cursor.fetchone()
            if user is None:
                print("user not found")
                return 0

            user_id, org_id = user
            cursor.execute("SELECT set_config('app.org_id', %s, true)", (str(org_id),))
            cursor.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s AND org_id = %s",
                (password_hash, user_id, org_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Could not update user password")

    print("Password changed. Log in again.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
