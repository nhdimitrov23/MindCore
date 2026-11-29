import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import patch

from backend import auth, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class AdminAccessTests(unittest.TestCase):
    def test_admin_pages_and_writes_require_admin_and_csrf(self):
        client = app.test_client()
        writes = (
            "/admin/sponsors",
            "/admin/sponsors/1/budget",
            "/admin/specialists/1/review",
            "/admin/volunteers/1/review",
            "/admin/accounts/1/remove",
        )
        self.assertEqual(client.get("/admin").status_code, 401)
        fields = {"csrf_token": form_token(client.get("/login"))}
        for path in writes:
            self.assertEqual(client.post(path, data=fields).status_code, 401)

        with patch("backend.auth.current_account", return_value=auth.Account(1, "Демо", "person")):
            self.assertEqual(client.get("/admin").status_code, 403)
            for path in writes:
                self.assertEqual(client.post(path, data=fields).status_code, 403)

        with patch("backend.auth.current_account", return_value=auth.Account(1, "Демо", "admin")):
            for path in writes:
                self.assertEqual(client.post(path).status_code, 400)


class AdminDatabaseTests(DatabaseTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        db.create_admin("ADMIN@mind-core.example", cls.demo_password)
        with db.connect() as connection:
            cls.admin_id = connection.execute(
                "SELECT id FROM accounts WHERE email = %s AND role = 'admin'", ("admin@mind-core.example",)
            ).fetchone()[0]

    def login(self, email, password=None):
        client = app.test_client()
        response = client.post(
            "/login",
            data={
                "csrf_token": form_token(client.get("/login")),
                "email": email,
                "password": password or self.demo_password,
            },
        )
        self.assertEqual(response.status_code, 303)
        return client

    def admin_post(self, client, path, **fields):
        return client.post(path, data={"csrf_token": form_token(client.get("/admin")), **fields})

    def test_sponsor_creation_and_budget_delta_are_audited_and_cannot_overdraw(self):
        client = self.login("admin@mind-core.example")
        password = secrets.token_urlsafe(18)
        email = "new-sponsor@mind-core.example"
        fields = {"email": email, "display_name": "Демо партньор", "password": password, "amount": "12,50"}
        self.assertEqual(self.admin_post(client, "/admin/sponsors", **fields, role="admin").status_code, 303)
        self.assertEqual(self.admin_post(client, "/admin/sponsors", **fields).status_code, 409)
        with db.connect() as connection:
            sponsor_id, role, password_hash = connection.execute(
                "SELECT id, role, password_hash FROM accounts WHERE email = %s", (email,)
            ).fetchone()
        self.assertEqual(role, "sponsor")
        self.assertNotEqual(password_hash, password)
        self.assertTrue(db.verify_password(password, password_hash))

        budget_path = f"/admin/sponsors/{sponsor_id}/budget"
        self.assertEqual(self.admin_post(
            client, budget_path, direction="subtract", amount="12,51", reason="Примерна корекция"
        ).status_code, 409)
        self.assertEqual(self.admin_post(
            client, budget_path, direction="add", amount="0.001", reason="Примерна корекция"
        ).status_code, 400)
        self.assertEqual(self.admin_post(
            client, budget_path, direction="subtract", amount="2,35", reason="Примерна корекция"
        ).status_code, 303)
        with db.connect() as connection:
            balance = connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE sponsor_id = %s", (sponsor_id,)
            ).fetchone()
            adjustments = connection.execute(
                """
                SELECT a.admin_id, a.delta_cents, a.balance_after_cents, a.reason
                FROM sponsor_budget_adjustments AS a
                JOIN sponsor_funds AS f ON f.id = a.fund_id
                WHERE f.sponsor_id = %s
                ORDER BY a.id
                """,
                (sponsor_id,),
            ).fetchall()
        self.assertEqual(balance, (1015,))
        self.assertEqual([(actor, delta, after) for actor, delta, after, _ in adjustments], [
            (self.admin_id, 1250, 1250), (self.admin_id, -235, 1015),
        ])
        self.assertEqual(adjustments[-1][3], "Примерна корекция")
        self.assertIn("10,15 €", self.login(email, password).get("/slots").get_data(as_text=True))

    def test_confirmed_account_removal_revokes_access_and_protects_admin(self):
        email = "remove-person@mind-core.example"
        with db.connect() as connection:
            person_id = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                VALUES (%s, 'Демо за премахване', 'person', %s)
                RETURNING id
                """,
                (email, db.hash_password(self.demo_password)),
            ).fetchone()[0]
        person = self.login(email)
        client = self.login("admin@mind-core.example")
        remove = f"/admin/accounts/{person_id}/remove"
        self.assertEqual(self.admin_post(client, remove).status_code, 400)
        self.assertEqual(self.admin_post(
            client, f"/admin/accounts/{self.admin_id}/remove", confirmed="yes"
        ).status_code, 403)
        self.assertEqual(self.admin_post(client, remove, confirmed="yes").status_code, 303)
        self.assertEqual(person.get("/slots").location, "/login")
        with db.connect() as connection:
            self.assertIsNone(connection.execute(
                "SELECT id FROM accounts WHERE id = %s", (person_id,)
            ).fetchone())

    def test_removal_preserves_active_bookings_access_and_funding_until_cancellation(self):
        specialist_email = "booked-specialist@mind-core.example"
        person_email = "booked-person@mind-core.example"
        start = datetime.now(UTC) + timedelta(days=3)
        with db.connect() as connection:
            password_hash, = connection.execute(
                "SELECT password_hash FROM accounts WHERE email = 'person@mind-core.example'"
            ).fetchone()
            specialist_id, person_id = (
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, password_hash)
                    VALUES (%s, %s, %s, %s) RETURNING id
                    """,
                    (email, name, role, password_hash),
                ).fetchone()[0]
                for email, name, role in (
                    (specialist_email, "Демо специалист", "specialist"),
                    (person_email, "Демо участник", "person"),
                )
            )
            slot_id, = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                VALUES (%s, %s, %s, 'standard') RETURNING id
                """,
                (specialist_id, start, start + timedelta(hours=1)),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO checkout_promotions (code, person_id, kind, scope, discount_percent, payer, active_until)
                VALUES ('REMOVAL-TEST-FIRST', %s, 'voucher', 'session', 100, 'sponsor', now() + interval '7 days')
                """,
                (person_id,),
            )

        client = self.login("admin@mind-core.example")
        person, specialist = self.login(person_email), self.login(specialist_email)
        review, quote = prepare_checkout(person, f"/checkout/slots/{slot_id}", voucher="REMOVAL-TEST-FIRST")
        self.assertEqual(review.status_code, 200)
        paid = person.post("/checkout/confirm", data=quote)
        self.assertEqual(paid.status_code, 303)
        with db.connect() as connection:
            booking_id, = connection.execute("SELECT id FROM bookings WHERE slot_id = %s", (slot_id,)).fetchone()
            fund_id, amount, balance = connection.execute(
                """
                SELECT f.id, e.amount_cents, f.balance_cents
                FROM funding_entries AS e JOIN sponsor_funds AS f ON f.id = e.fund_id
                WHERE e.booking_id = %s
                """,
                (booking_id,),
            ).fetchone()

        for account_id in (specialist_id, person_id):
            response = self.admin_post(client, f"/admin/accounts/{account_id}/remove", confirmed="yes")
            self.assertEqual(response.status_code, 409)
            self.assertIn(f"резервация № {booking_id}", response.get_data(as_text=True))
        with db.connect() as connection:
            connection.execute(
                """
                UPDATE slots SET starts_at = now() - interval '5 minutes', ends_at = now() + interval '5 minutes'
                WHERE id = %s
                """,
                (slot_id,),
            )
        self.assertEqual(self.admin_post(
            client, f"/admin/accounts/{specialist_id}/remove", confirmed="yes",
        ).status_code, 409)
        self.assertEqual(specialist.get("/account").status_code, 200)
        self.assertIn("Резервацията е потвърдена", person.get(paid.location).get_data(as_text=True))

        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE id = %s", (fund_id,),
            ).fetchone(), (balance,))
            connection.execute(
                "UPDATE slots SET starts_at = %s, ends_at = %s WHERE id = %s",
                (start, start + timedelta(hours=1), slot_id),
            )

        cancelled = specialist.post(f"/slots/{slot_id}/cancel", data={
            "csrf_token": form_token(specialist.get("/slots")),
            "confirmed": "yes",
        })
        self.assertEqual(cancelled.status_code, 303)
        self.assertEqual(self.admin_post(
            client, f"/admin/accounts/{specialist_id}/remove", confirmed="yes",
        ).status_code, 303)
        self.assertEqual(specialist.get("/slots").location, "/login")
        self.assertIn("Резервацията е отменена", person.get(paid.location).get_data(as_text=True))
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE id = %s", (fund_id,),
            ).fetchone(), (balance + amount,))

    def test_removing_a_sponsor_preserves_the_fund_and_revokes_an_existing_session(self):
        sponsor = self.login("sponsor@mind-core.example")
        client = self.login("admin@mind-core.example")
        with db.connect() as connection:
            sponsor_id, balance = connection.execute(
                """
                SELECT a.id, f.balance_cents FROM accounts AS a
                JOIN sponsor_funds AS f ON f.sponsor_id = a.id
                WHERE a.email = 'sponsor@mind-core.example'
                """
            ).fetchone()
        self.assertEqual(self.admin_post(
            client, f"/admin/accounts/{sponsor_id}/remove", confirmed="yes"
        ).status_code, 303)
        self.assertEqual(self.admin_post(
            client, f"/admin/accounts/{sponsor_id}/remove", confirmed="yes"
        ).status_code, 409)
        self.assertEqual(sponsor.get("/slots").location, "/login")
        with db.connect() as connection:
            account = connection.execute(
                """
                SELECT a.status, f.balance_cents FROM accounts AS a
                JOIN sponsor_funds AS f ON f.sponsor_id = a.id WHERE a.id = %s
                """,
                (sponsor_id,),
            ).fetchone()
            remaining_sessions = connection.execute(
                "SELECT count(*) FROM web_sessions WHERE account_id = %s", (sponsor_id,)
            ).fetchone()[0]
        self.assertEqual(account, ("disabled", balance))
        self.assertEqual(remaining_sessions, 0)

    def test_review_requires_a_complete_specialist_profile_and_preserves_volunteer_role(self):
        with db.connect() as connection:
            specialist_id = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, status, password_hash)
                VALUES ('pending@mind-core.example', 'Демо кандидат', 'specialist', 'pending', %s)
                RETURNING id
                """,
                (db.hash_password(self.demo_password),),
            ).fetchone()[0]
            application_id = connection.execute(
                """
                INSERT INTO volunteer_applications (account_id, university, study_year)
                SELECT id, 'Демо университет', 3 FROM accounts WHERE email = 'person@mind-core.example'
                RETURNING id
                """
            ).fetchone()[0]
        client = self.login("admin@mind-core.example")
        specialist_review = f"/admin/specialists/{specialist_id}/review"
        volunteer_review = f"/admin/volunteers/{application_id}/review"
        self.assertEqual(self.admin_post(client, specialist_review, decision="approve").status_code, 409)
        with db.connect() as connection:
            review_id = connection.execute(
                """
                INSERT INTO specialist_profile_reviews (account_id, details)
                VALUES (%s, '{"display_name":"Демо кандидат","city":"Бургас","office_address":"Демо адрес",
                    "qualification":"Демо квалификация","delivery":"in_person","latitude":null}')
                RETURNING id
                """,
                (specialist_id,),
            ).fetchone()[0]
        page = client.get("/admin").get_data(as_text=True)
        self.assertIn("Демо квалификация", page)
        self.assertIn("Демо университет", page)
        self.assertEqual(self.admin_post(client, specialist_review, decision="approve", review_id=review_id).status_code, 303)
        self.assertEqual(self.admin_post(client, specialist_review, decision="reject", review_id=review_id).status_code, 409)
        self.assertEqual(self.admin_post(client, volunteer_review, decision="approve").status_code, 303)
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT status FROM accounts WHERE id = %s", (specialist_id,)
            ).fetchone(), ("active",))
            self.assertEqual(connection.execute(
                """
                SELECT a.role, a.status, v.status
                FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
                WHERE v.id = %s
                """,
                (application_id,),
            ).fetchone(), ("person", "active", "approved"))

    def test_concurrent_budget_deductions_cannot_overdraw(self):
        clients = [self.login("admin@mind-core.example") for _ in range(2)]
        response = self.admin_post(
            clients[0], "/admin/sponsors",
            email="concurrent-sponsor@mind-core.example", display_name="Демо фонд",
            password=secrets.token_urlsafe(18), amount="10",
        )
        self.assertEqual(response.status_code, 303)
        with db.connect() as connection:
            sponsor_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'concurrent-sponsor@mind-core.example'"
            ).fetchone()[0]
        tokens = [form_token(client.get("/admin")) for client in clients]
        start = Barrier(2)

        def deduct(index):
            start.wait(timeout=5)
            return clients[index].post(
                f"/admin/sponsors/{sponsor_id}/budget",
                data={
                    "csrf_token": tokens[index], "amount": "7",
                    "direction": "subtract", "reason": "Демо корекция",
                },
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(deduct, range(2))), [303, 409])

        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE sponsor_id = %s", (sponsor_id,)
            ).fetchone(), (300,))
