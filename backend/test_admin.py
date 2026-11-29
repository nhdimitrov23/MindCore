import re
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


class AdminFundingSummaryTests(DatabaseTestCase):
    def test_both_admin_pages_explain_available_budget_from_stored_funds_and_holds(self):
        email = "budget-admin@mind-core.example"
        db.create_admin(email, self.demo_password)
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 2500 WHERE sponsor_id IS NULL")
            retired, = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, status, password_hash)
                SELECT 'retired@mind-core.example', 'Бивш спонсор', 'sponsor', 'disabled', password_hash
                FROM accounts WHERE email = 'sponsor@mind-core.example' RETURNING id
                """
            ).fetchone()
            connection.execute(
                "INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (%s, 10000)", (retired,)
            )
            connection.execute(
                """
                INSERT INTO checkout_promotions (
                    code, person_id, kind, scope, discount_percent, payer, active_until, support_budget_cents
                )
                SELECT 'DEMO-HOLD', id, 'voucher', 'session', 100, 'sponsor', now() + interval '1 day', 4000
                FROM accounts WHERE email = 'person@mind-core.example'
                """
            )
        client = app.test_client()
        self.assertEqual(client.post("/login", data={
            "csrf_token": form_token(client.get("/login")), "email": email, "password": self.demo_password,
        }).status_code, 303)
        for path in ("/admin", "/admin/checkout"):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                page = response.get_data(as_text=True)
                for label, amount in (
                    ("Общ фонд", "25"),
                    ("Активни спонсорски фондове", "400"),
                    ("Обща наличност", "425"),
                    ("Заделено за подкрепа", "40"),
                    ("Свободни средства", "385"),
                ):
                    self.assertRegex(page, rf"<dt>{label}</dt>\s*<dd>{amount} €</dd>")


class AdminFundingActivityTests(DatabaseTestCase):
    def test_funding_history_displays_stored_events_and_appointment_in_bulgaria_time(self):
        email = "timeline-admin@mind-core.example"
        db.create_admin(email, self.demo_password)
        with db.connect() as connection:
            fund_id, = connection.execute("SELECT id FROM sponsor_funds WHERE sponsor_id IS NOT NULL").fetchone()
            slot_id, = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind, cancelled_at)
                SELECT id, '2026-12-12 12:00:00+00', '2026-12-12 13:00:00+00', 'standard', '2026-11-29 10:04:43+00'
                FROM accounts WHERE role = 'specialist' RETURNING id
                """
            ).fetchone()
            booking_id, = connection.execute(
                """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents, created_at)
                SELECT %s, id, 100, 4000, '2026-11-29 10:04:12+00'
                FROM accounts WHERE role = 'person' RETURNING id
                """,
                (slot_id,),
            ).fetchone()
            connection.execute(
                "INSERT INTO funding_entries (booking_id, fund_id, amount_cents) VALUES (%s, %s, 4000)",
                (booking_id, fund_id),
            )
            connection.execute(
                """
                INSERT INTO sponsor_contributions (id, fund_id, amount_cents, status, created_at, resolved_at)
                VALUES ('0a3b7d5f-7317-4ad3-b37c-da46912265de', %s, 1000, 'credited',
                        '2026-07-12 23:57:00+00', '2026-07-12 23:59:53+00')
                """,
                (fund_id,),
            )
            connection.execute(
                """
                INSERT INTO sponsor_contributions (id, fund_id, amount_cents, status, created_at, resolved_at)
                SELECT 'a77907e9-04f9-4e5c-ae84-8cff157fe3ec', id, 2500, 'credited',
                       '2026-11-29 09:57:00+00', '2026-11-29 09:58:01+00'
                FROM sponsor_funds WHERE sponsor_id IS NULL
                """
            )
            connection.execute(
                """
                INSERT INTO sponsor_budget_adjustments
                    (fund_id, admin_id, delta_cents, balance_after_cents, reason, created_at)
                SELECT %s, id, 150000, 150000, 'Начален бюджет', '2026-11-29 09:59:22+00'
                FROM accounts WHERE email = %s
                """,
                (fund_id, email),
            )
        client = app.test_client()
        self.assertEqual(client.post("/login", data={
            "csrf_token": form_token(client.get("/login")), "email": email, "password": self.demo_password,
        }).status_code, 303)
        response = client.get("/admin")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        history = page.split('id="funding-activity-heading"', 1)[1].split("</section>", 1)[0]
        for label, amount in (
            ("Вноска от спонсор", "+10 €"),
            ("Дарение в общия фонд", "+25 €"),
            ("Промяна на бюджета", "+1500 €"),
        ):
            self.assertRegex(history, rf"{label}</span>\s*<strong>{re.escape(amount)}</strong>")
        self.assertIn("Начален бюджет", history)
        def times(markup):
            return [
                (datetime.fromisoformat(timestamp).astimezone(UTC), label)
                for timestamp, label in re.findall(r'<time datetime="([^"]+)">([^<]+)</time>', markup)
            ]

        appointment = (datetime(2026, 12, 12, 12, tzinfo=UTC), "12.12.2026, 14:00")
        self.assertEqual(times(history), [
            (datetime(2026, 11, 29, 10, 4, 43, tzinfo=UTC), "29.11.2026, 12:04:43"), appointment,
            (datetime(2026, 11, 29, 10, 4, 12, tzinfo=UTC), "29.11.2026, 12:04:12"), appointment,
            (datetime(2026, 11, 29, 9, 59, 22, tzinfo=UTC), "29.11.2026, 11:59:22"),
            (datetime(2026, 11, 29, 9, 58, 1, tzinfo=UTC), "29.11.2026, 11:58:01"),
            (datetime(2026, 7, 12, 23, 59, 53, tzinfo=UTC), "13.07.2026, 02:59:53"),
        ])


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
