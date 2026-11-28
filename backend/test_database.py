import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.errors import UniqueViolation

from backend import auth, db
from backend.main import app
from backend.test_m2 import form_token, prepare_checkout


class DatabaseConfigTests(unittest.TestCase):
    def test_uses_project_env_file_unless_an_override_is_set(self):
        with TemporaryDirectory() as folder:
            config = Path(folder) / ".env"
            config.write_bytes(b"# Local fixture\r\nDATABASE_URL=postgresql://local-fixture\r\n")
            with patch.object(db, "ENV_FILE", config):
                with patch.dict(os.environ, DATABASE_URL=""):
                    self.assertEqual(db.get_database_url(), "postgresql://local-fixture")
                with patch.dict(os.environ, DATABASE_URL="postgresql://override"):
                    self.assertEqual(db.get_database_url(), "postgresql://override")


class DatabaseTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema_name = f"dead_air_test_{uuid4().hex}"
        schema = sql.Identifier(schema_name)
        with db.connect() as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        cls.addClassCleanup(cls.drop_schema, schema)
        dsn = make_conninfo(db.get_database_url(), options=f"-csearch_path={schema_name}")
        cls.enterClassContext(patch.dict(os.environ, DATABASE_URL=dsn))
        db.migrate()
        cls.demo_password = secrets.token_urlsafe(18)
        db.seed(cls.demo_password)

    @staticmethod
    def drop_schema(schema):
        with db.connect() as connection:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


class DatabaseTests(DatabaseTestCase):
    def test_signup_requires_age_confirmation_and_creates_a_participant_who_can_sign_in(self):
        client = app.test_client()
        signup = client.get("/signup")
        self.assertEqual(signup.status_code, 200)
        self.assertIn("Навършил/а съм 18 години", signup.get_data(as_text=True))
        password = secrets.token_hex(4)
        email = f"new-{uuid4().hex}@dead-air.example"
        fields = {
            "csrf_token": form_token(signup),
            "email": email.upper(),
            "password": password,
            "role": "sponsor",
            "display_name": "Демо Участник",
        }
        unchecked = client.post("/signup", data={**fields, "password": ""})
        self.assertEqual(unchecked.status_code, 400)
        self.assertIn("Сайтът е само за хора на 18 и повече години.", unchecked.get_data(as_text=True))
        self.assertEqual(client.post("/signup", data={**fields, "age_confirmed": "no"}).status_code, 400)
        self.assertEqual(client.post("/signup", data={
            **fields, "age_confirmed": "yes", "csrf_token": "",
        }).status_code, 400)
        with db.connect() as connection:
            self.assertIsNone(connection.execute(
                "SELECT id FROM accounts WHERE email = %s", (email,),
            ).fetchone())
        fields["age_confirmed"] = "yes"
        too_short = client.post("/signup", data={**fields, "password": password[:-1]})
        self.assertEqual(too_short.status_code, 400)
        self.assertIn("Паролата трябва да е поне 8 знака.", too_short.get_data(as_text=True))
        registered = client.post("/signup", data=fields)
        self.assertEqual((registered.status_code, registered.location), (303, "/login"))
        duplicate = client.post("/signup", data={**fields, "password": "another-fake-password"})
        self.assertEqual((duplicate.status_code, duplicate.location), (303, "/login"))
        with db.connect() as connection:
            role, stored, display_name = connection.execute(
                "SELECT role, password_hash, display_name FROM accounts WHERE email = %s", (email,),
            ).fetchone()
        self.assertEqual(role, "person")
        self.assertEqual(display_name, "Демо Участник")
        self.assertNotEqual(stored, password)
        self.assertTrue(db.verify_password(password, stored))
        login = client.get("/login")
        self.assertNotIn("specialist@dead-air.example", login.get_data(as_text=True))
        self.assertEqual(client.post("/login", data={
            "email": email, "password": password, "csrf_token": form_token(login),
        }).location, "/slots")
        self.assertIn("Вашите резервации", client.get("/slots").get_data(as_text=True))

        longer_password = secrets.token_urlsafe(100)
        self.assertGreater(len(longer_password), 128)
        long_signup = app.test_client()
        self.assertEqual(long_signup.post("/signup", data={
            **fields,
            "csrf_token": form_token(long_signup.get("/signup")),
            "email": f"long-{uuid4().hex}@dead-air.example",
            "password": longer_password,
        }).status_code, 303)

    def test_participant_signup_saves_city_and_preserves_it_on_duplicate_signup(self):
        client = app.test_client()
        email = f"city-{uuid4().hex}@dead-air.example"
        password = secrets.token_urlsafe(12)
        fields = {
            "csrf_token": form_token(client.get("/signup")),
            "email": email,
            "password": password,
            "age_confirmed": "yes",
            "display_name": "Демо Участник",
        }
        invalid = client.post("/signup", data={**fields, "city": "x" * 101})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('aria-invalid="true"', invalid.get_data(as_text=True))
        first = client.post("/signup", data={**fields, "city": "  Burgas  "})
        duplicate = client.post("/signup", data={**fields, "city": "Варна"})
        self.assertEqual((first.status_code, first.location), (303, "/login"))
        self.assertEqual((duplicate.status_code, duplicate.location), (303, "/login"))
        with db.connect() as connection:
            profile = connection.execute(
                """
                SELECT p.city FROM account_profiles AS p
                JOIN accounts AS a ON a.id = p.account_id WHERE a.email = %s
                """,
                (email,),
            ).fetchone()
        self.assertEqual(profile, ("Бургас",))

        login = client.get("/login")
        self.assertEqual(client.post("/login", data={
            "csrf_token": form_token(login), "email": email, "password": password,
        }).status_code, 303)
        directory = client.get("/therapists")
        self.assertEqual(directory.status_code, 200)
        self.assertRegex(directory.get_data(as_text=True), r'id="browse-city"[^>]+value="Бургас"')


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

    def test_relogin_revokes_the_previous_session_and_expired_sessions_are_rejected(self):
        client = app.test_client()

        def sign_in(role):
            response = client.post(
                "/login",
                data={
                    "email": f"{role}@dead-air.example",
                    "password": self.demo_password,
                    "csrf_token": form_token(client.get("/login")),
                },
            )
            self.assertEqual(response.status_code, 303)
            return client.get_cookie(auth.COOKIE_NAME).value

        previous_token = sign_in("person")
        current_token = sign_in("sponsor")
        self.assertNotEqual(previous_token, current_token)
        self.assertIn("Спонсорство", client.get("/slots").get_data(as_text=True))

        prior_session = app.test_client()
        prior_session.set_cookie(auth.COOKIE_NAME, previous_token)
        self.assertEqual(prior_session.get("/slots").location, "/login")

        with db.connect() as connection:
            updated = connection.execute(
                "UPDATE web_sessions SET expires_at = now() WHERE token_digest = %s",
                (auth.session_digest(current_token),),
            ).rowcount
        self.assertEqual(updated, 1)
        self.assertEqual(client.get("/slots").location, "/login")

    def test_m2_flow_uses_live_sessions_and_reserves_only_once(self):
        def login(email):
            client = app.test_client()
            token = form_token(client.get("/login"))
            response = client.post(
                "/login",
                data={"email": email, "password": self.demo_password, "csrf_token": token},
            )
            self.assertEqual(response.status_code, 303)
            return client

        specialist = login("specialist@dead-air.example")
        person = login("person@dead-air.example")
        sponsor = login("sponsor@dead-air.example")
        self.assertIn("Спонсорство", sponsor.get("/slots").get_data(as_text=True))
        sponsor_fields = {"csrf_token": form_token(sponsor.get("/slots"))}
        self.assertEqual(sponsor.post("/slots", data=sponsor_fields).status_code, 403)

        day = (datetime.now(UTC) + timedelta(days=7)).strftime("%Y-%m-%d")
        start, end = f"{day}T12:00", f"{day}T13:00"
        specialist_token = form_token(specialist.get("/slots"))
        publish = {"csrf_token": specialist_token, "starts_at": start, "ends_at": end}
        self.assertEqual(specialist.post("/slots", data=publish).status_code, 303)
        overlap = {**publish, "starts_at": f"{day}T12:30", "ends_at": f"{day}T13:30"}
        self.assertEqual(specialist.post("/slots", data=overlap).status_code, 409)
        with db.connect() as connection:
            slot_id = connection.execute(
                "SELECT id FROM slots WHERE kind = 'standard' AND starts_at = %s",
                (datetime.fromisoformat(f"{start}+00:00"),),
            ).fetchone()[0]

        dashboard = person.get(f"/slots?day={day}")
        path = f"/slots/{slot_id}/reserve"
        self.assertIn(f"/checkout/slots/{slot_id}", dashboard.get_data(as_text=True))
        reserve = {"csrf_token": form_token(dashboard)}
        competitor = login("person@dead-air.example")
        checkout_path = person.post(path, data=reserve).location
        self.assertEqual(checkout_path, f"/checkout/slots/{slot_id}")
        _, first_quote = prepare_checkout(person, checkout_path)
        _, second_quote = prepare_checkout(competitor, checkout_path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(person.post, "/checkout/confirm", data=first_quote)
            second = pool.submit(competitor.post, "/checkout/confirm", data=second_quote)
            statuses = sorted((first.result().status_code, second.result().status_code))
        self.assertEqual(statuses, [303, 409])
        self.assertEqual(person.get(checkout_path).status_code, 409)
        self.assertIn("Резервиран", specialist.get("/slots").get_data(as_text=True))

        cookie = person.get_cookie(auth.COOKIE_NAME).value
        with db.connect() as connection:
            booking = connection.execute(
                """
                SELECT a.email, b.person_charge_cents, b.specialist_payment_cents
                FROM bookings AS b JOIN accounts AS a ON a.id = b.person_id
                WHERE b.slot_id = %s
                """,
                (slot_id,),
            ).fetchall()
            self.assertEqual(booking, [("person@dead-air.example", 4000, 4000)])
        self.assertEqual(person.post("/logout", data=reserve).status_code, 303)
        self.assertEqual(person.get("/slots").location, "/login")
        with db.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM web_sessions WHERE token_digest = %s", (auth.session_digest(cookie),)
            ).fetchone()
            self.assertIsNone(row)


if __name__ == "__main__":
    unittest.main()
