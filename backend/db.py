"""PostgreSQL connection and local database setup for Mind Core."""

import argparse
import getpass
import hashlib
import os
import secrets
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).with_name("migrations")
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEMO_SPONSOR_EMAIL = "sponsor@mind-core.example"
DEMO_ACCOUNTS = (
    ("person@mind-core.example", "Участник", "person"),
    ("specialist@mind-core.example", "Специалист", "specialist"),
    (DEMO_SPONSOR_EMAIL, "Спонсор", "sponsor"),
)
DEMO_FUND_CENTS = 40_000
DUMMY_PASSWORD_HASH = "scrypt:65536:8:2:" + "00" * 16 + ":" + "00" * 64


class DatabaseConfigurationError(ValueError):
    """The configured database connection does not meet the app's requirements."""


def get_database_url():
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if dsn:
        return dsn

    try:
        with ENV_FILE.open(encoding="utf-8-sig") as env_file:
            for line in env_file:
                name, _, value = line.partition("=")
                if name.strip() == "DATABASE_URL" and value.strip():
                    return value.strip()
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        raise DatabaseConfigurationError("Could not read DATABASE_URL from the project .env.") from None
    raise DatabaseConfigurationError("Set DATABASE_URL for the dedicated application role.")


def connect():
    """Open a connection using the application role's DATABASE_URL."""
    connection = psycopg.connect(get_database_url(), connect_timeout=5)
    try:
        with connection.transaction():
            identity = connection.execute(
                """
                SELECT current_database(), session_user, current_user,
                       rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                FROM pg_catalog.pg_roles WHERE rolname = current_user
                """
            ).fetchone()
            if identity != ("mind_core", "mind_core_app", "mind_core_app", False):
                raise DatabaseConfigurationError(
                    "Use the dedicated mind_core_app role on mind_core without elevated privileges."
                )
    except BaseException:
        connection.close()
        raise
    return connection


def migrate():
    """Apply pending SQL files and record them in the same transaction."""
    count = 0
    with connect() as connection:
        # Serialize migration runs, including creation of the tracking table.
        connection.execute("SELECT pg_advisory_xact_lock(41522, 1)")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                name TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        applied = {name for (name,) in connection.execute("SELECT name FROM schema_migrations")}
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            if migration.name in applied:
                continue
            connection.execute(migration.read_text(encoding="utf-8"), prepare=False)
            connection.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (migration.name,))
            count += 1
    return count


def password_key(password, salt):
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=65536, r=8, p=2, maxmem=128 * 1024**2
    )


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"scrypt:65536:8:2:{salt.hex()}:{password_key(password, salt).hex()}"


def verify_password(password, stored):
    try:
        scheme, cost, block, parallel, salt, expected = stored.split(":")
        if (scheme, cost, block, parallel) != ("scrypt", "65536", "8", "2"):
            return False
        salt_bytes = bytes.fromhex(salt)
        digest = bytes.fromhex(expected)
    except ValueError:
        return False
    if len(salt_bytes) != 16 or len(digest) != 64:
        return False
    return secrets.compare_digest(password_key(password, salt_bytes), digest)


def seed(password):
    """Insert fictional accounts and their fund without resetting existing rows."""
    if len(password) < 12:
        raise ValueError("Use a demo password of at least 12 characters.")
    accounts = [
        (email, name, role, hash_password(password))
        for email, name, role in DEMO_ACCOUNTS
    ]
    with connect() as connection, connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO accounts (email, display_name, role, password_hash)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            """,
            accounts,
        )
        cursor.execute(
            """
            INSERT INTO sponsor_funds (sponsor_id, balance_cents)
            SELECT id, %s FROM accounts WHERE email = %s AND role = 'sponsor'
            ON CONFLICT (sponsor_id) DO NOTHING
            """,
            (DEMO_FUND_CENTS, DEMO_SPONSOR_EMAIL),
        )


def create_admin(email, password):
    """Create a separate admin login while preserving any existing account."""
    from pydantic import ValidationError

    from backend.auth import LoginFields

    try:
        fields = LoginFields(email=email, password=password)
    except ValidationError:
        raise ValueError("Enter a valid admin email and password.") from None
    if len(fields.password) < 12:
        raise ValueError("Use an admin password of at least 12 characters.")
    password_hash = hash_password(fields.password)
    with connect() as connection:
        account = connection.execute(
            """
            INSERT INTO accounts (email, display_name, role, password_hash)
            VALUES (%s, 'Администратор', 'admin', %s)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (fields.email, password_hash),
        ).fetchone()
    if account is None:
        raise ValueError("An account with that email already exists.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("migrate", "seed", "create-admin"))
    parser.add_argument("email", nargs="?")
    args = parser.parse_args()
    if (args.command == "create-admin") != bool(args.email):
        parser.error("Provide an email address only with create-admin.")

    try:
        if args.command == "migrate":
            print(f"Applied {migrate()} migration(s).")
        elif args.command == "seed":
            seed(getpass.getpass("Password for new fictional demo accounts: "))
            print("Fictional demo seed finished. Existing rows were preserved.")
        else:
            password = getpass.getpass("Admin password: ")
            if password != getpass.getpass("Confirm admin password: "):
                raise ValueError("Passwords do not match.")
            create_admin(args.email, password)
            print("Admin account created.")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except psycopg.OperationalError:
        parser.exit(1, "Database connection failed. Check DATABASE_URL and PostgreSQL.\n")


if __name__ == "__main__":
    main()
