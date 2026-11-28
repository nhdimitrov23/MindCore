import os
import secrets
import unittest
from unittest.mock import patch
from uuid import uuid4

from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.errors import UniqueViolation

from backend import db


class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema_name = f"dead_air_test_{uuid4().hex}"
        schema = sql.Identifier(schema_name)
        with db.connect() as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        cls.addClassCleanup(cls.drop_schema, schema)
        dsn = make_conninfo(os.environ["DATABASE_URL"], options=f"-csearch_path={schema_name}")
        cls.enterClassContext(patch.dict(os.environ, DATABASE_URL=dsn))
        db.migrate()
        db.seed(secrets.token_urlsafe(18))

    @staticmethod
    def drop_schema(schema):
        with db.connect() as connection:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

    def test_rejects_a_url_for_the_wrong_database(self):
        dsn = make_conninfo(os.environ["DATABASE_URL"], dbname="postgres")
        with (
            patch.dict(os.environ, DATABASE_URL=dsn),
            self.assertRaisesRegex(ValueError, "dedicated dead_air_app role on dead_air"),
            db.connect(),
        ):
            pass

    def test_setup_is_repeatable_and_preserves_existing_rows(self):
        def snapshot():
            with db.connect() as connection:
                migrations = connection.execute(
                    "SELECT name, applied_at FROM schema_migrations ORDER BY name"
                ).fetchall()
                accounts = connection.execute(
                    """
                    SELECT email, role, password_hash FROM accounts
                    WHERE email IN (
                        'person@dead-air.example', 'specialist@dead-air.example',
                        'sponsor@dead-air.example'
                    )
                    ORDER BY role
                    """
                ).fetchall()
                funds = connection.execute(
                    """
                    SELECT fund.id, fund.balance_cents FROM sponsor_funds AS fund
                    JOIN accounts ON accounts.id = fund.sponsor_id
                    WHERE accounts.email = 'sponsor@dead-air.example'
                    """
                ).fetchall()
            return migrations, accounts, funds

        migrations, accounts, funds = snapshot()
        self.assertIn("001_initial.sql", [name for name, _ in migrations])
        self.assertEqual([role for _, role, _ in accounts], ["person", "specialist", "sponsor"])
        self.assertTrue(all(password_hash.startswith("scrypt:") for _, _, password_hash in accounts))
        self.assertEqual([balance for _, balance in funds], [40_000])
        changed_balance = 39_999
        with db.connect() as connection:
            connection.execute(
                "UPDATE sponsor_funds SET balance_cents = %s WHERE id = %s",
                (changed_balance, funds[0][0]),
            )
        db.migrate()
        db.seed(secrets.token_urlsafe(18))
        self.assertEqual(snapshot(), (migrations, accounts, [(funds[0][0], changed_balance)]))

    def test_postgres_rejects_a_second_booking_for_one_slot(self):
        with db.connect() as connection:
            slot_id = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                SELECT id, now(), now() + interval '1 hour', 'sponsored'
                FROM accounts WHERE email = 'specialist@dead-air.example'
                RETURNING id
                """
            ).fetchone()[0]
            book = """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                SELECT %s, id, 100, 4000 FROM accounts WHERE email = 'person@dead-air.example'
            """
            connection.execute(book, (slot_id,))
            with self.assertRaises(UniqueViolation) as error, connection.transaction():
                connection.execute(book, (slot_id,))
            self.assertEqual(error.exception.diag.constraint_name, "bookings_slot_id_key")
            connection.rollback()


if __name__ == "__main__":
    unittest.main()
