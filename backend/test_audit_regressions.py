from datetime import UTC, datetime, timedelta
from uuid import UUID

from backend import checkout, db, slots, support
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class AuditRegressionTests(DatabaseTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        db.create_admin("audit-admin@mind-core.example", cls.demo_password)

    def login(self, email):
        client = app.test_client()
        response = client.post("/login", data={
            "csrf_token": form_token(client.get("/login")), "email": email, "password": self.demo_password,
        })
        self.assertEqual(response.status_code, 303)
        return client

    def account(self, role, name):
        email = f"{name}@mind-core.example"
        with db.connect() as connection:
            account_id, = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT %s, %s, %s, password_hash FROM accounts WHERE email = 'person@mind-core.example'
                RETURNING id
                """,
                (email, "Рая Демо" if role == "specialist" else "Алекс Демо", role),
            ).fetchone()
        return account_id, self.login(email)

    def post(self, client, path, source, **data):
        return client.post(path, data={"csrf_token": form_token(client.get(source)), **data})

    def create_slot(self, specialist_id, *, day=3):
        starts = datetime.now(UTC) + timedelta(days=day)
        with db.connect() as connection:
            slot_id, = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                VALUES (%s, %s, %s, 'standard') RETURNING id
                """,
                (specialist_id, starts, starts + timedelta(hours=1)),
            ).fetchone()
        return slot_id

    def advance_slot(self, slot_id, *, finished=False):
        starts = datetime.now(UTC) - timedelta(minutes=25)
        ends = starts + timedelta(minutes=15 if finished else 60)
        with db.connect() as connection:
            connection.execute("UPDATE slots SET starts_at = %s, ends_at = %s WHERE id = %s", (starts, ends, slot_id))

    def confirm_order(self, client, path, **selection):
        page, quote = prepare_checkout(client, path, **selection)
        self.assertEqual(page.status_code, 200)
        if selection.get("credit_id"):
            quote["outcome"] = "use_credit"
        response = client.post("/checkout/confirm", data=quote)
        self.assertEqual(response.status_code, 303)
        return response.location

    def approve_office(self, admin, specialist, specialist_id, address, directions):
        profile = self.post(
            specialist, "/account", "/account", display_name="Рая Демо", city="Бургас",
            qualification="Примерна квалификация", delivery="in_person", office_address=address,
            office_directions=directions,
        )
        self.assertEqual(profile.status_code, 303)
        with db.connect() as connection:
            review_id, = connection.execute(
                "SELECT id FROM specialist_profile_reviews WHERE account_id = %s AND status = 'pending'",
                (specialist_id,),
            ).fetchone()
        approval = self.post(
            admin, f"/admin/specialists/{specialist_id}/review", "/admin", review_id=review_id, decision="approve",
        )
        self.assertEqual(approval.status_code, 303)

    def approve_support(self, admin, person, person_id, option, budget):
        request = self.post(
            person, "/checkout/support", "/checkout/courses", option=option, budget=budget,
        )
        self.assertEqual(request.status_code, 303)
        with db.connect() as connection:
            request_id, = connection.execute(
                "SELECT id FROM participant_support_requests WHERE person_id = %s AND status = 'pending'",
                (person_id,),
            ).fetchone()
        approved = self.post(
            admin, f"/admin/checkout/support/{request_id}/review", "/admin/checkout", decision="approve",
        )
        self.assertEqual(approved.status_code, 303)
        with db.connect() as connection:
            code, = connection.execute(
                """
                SELECT p.code FROM checkout_promotions AS p
                JOIN participant_support_requests AS r ON r.promotion_id = p.id WHERE r.id = %s
                """,
                (request_id,),
            ).fetchone()
        return code

    def test_booking_address_survives_a_move_and_stale_quotes_require_review(self):
        admin = self.login("audit-admin@mind-core.example")
        specialist_id, specialist = self.account("specialist", "address-specialist")
        _, person = self.account("person", "address-person")
        self.approve_office(admin, specialist, specialist_id, "Демо адрес А", "Демо вход А")
        first, second = (self.create_slot(specialist_id, day=day) for day in (3, 4))
        first_receipt = self.confirm_order(person, f"/checkout/slots/{first}")
        _, stale = prepare_checkout(person, f"/checkout/slots/{second}")
        with app.app_context():
            signer = checkout.signer()
            old_quote = signer.loads(stale["quote"])
            del old_quote["location"]
            legacy = {**stale, "quote": signer.dumps(old_quote)}
        response = person.post("/checkout/confirm", data=legacy)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Прегледът на часа е остарял", response.get_data(as_text=True))

        self.approve_office(admin, specialist, specialist_id, "Демо адрес Б", "Демо вход Б")
        response = person.post("/checkout/confirm", data=stale)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Адресът на кабинета се е променил", response.get_data(as_text=True))
        self.assertIn("Демо адрес Б", person.get(f"/therapists/{specialist_id}").get_data(as_text=True))
        for url in (first_receipt, "/slots"):
            page = person.get(url).get_data(as_text=True)
            self.assertIn("Демо адрес А", page)
            self.assertIn("Демо вход А", page)
            self.assertNotIn("Демо адрес Б", page)

        second_receipt = self.confirm_order(person, f"/checkout/slots/{second}")
        self.assertIn("Демо адрес Б", person.get(second_receipt).get_data(as_text=True))

    def test_voucher_hold_survives_a_cancelled_booking_but_releases_when_another_begins(self):
        admin = self.login("audit-admin@mind-core.example")
        specialist_id, specialist = self.account("specialist", "hold-specialist")
        person_id, person = self.account("person", "hold-person")
        self.approve_support(admin, person, person_id, "first_session", "1")
        first, second = (self.create_slot(specialist_id, day=day) for day in (5, 6))
        self.confirm_order(person, f"/checkout/slots/{first}")
        with db.connect() as connection:
            self.assertEqual(slots.reserved_draw_budget(connection), 4000)
            self.assertTrue(support.has_active_offer(connection, person_id))
        self.assertEqual(self.post(specialist, f"/slots/{first}/cancel", "/slots", confirmed="yes").status_code, 303)
        with db.connect() as connection:
            self.assertEqual(slots.reserved_draw_budget(connection), 4000)
            self.assertTrue(slots.has_first_session_voucher(connection, person_id))

        self.confirm_order(person, f"/checkout/slots/{second}")
        self.advance_slot(second)
        with db.connect() as connection:
            self.assertEqual(slots.reserved_draw_budget(connection), 0)
            self.assertFalse(support.has_active_offer(connection, person_id))
        self.assertIn("Неприложим", person.get("/checkout/courses").get_data(as_text=True))

    def test_withdrawal_requires_explicit_resolution_and_returns_unused_package_shares_once(self):
        admin = self.login("audit-admin@mind-core.example")
        specialist_id, specialist = self.account("specialist", "refund-specialist")
        person_id, person = self.account("person", "refund-person")
        published = self.post(
            admin, "/admin/checkout/courses", "/admin/checkout", title="Демо пакет за възстановяване",
            specialist_id=specialist_id, session_count=3, discount_percent=20,
        )
        self.assertEqual(published.status_code, 303)
        with db.connect() as connection:
            course_id, = connection.execute(
                "SELECT id FROM session_courses WHERE specialist_id = %s", (specialist_id,),
            ).fetchone()
        code = self.approve_support(admin, person, person_id, course_id, "60")
        receipt = self.confirm_order(person, f"/checkout/courses/{course_id}", discount=code)
        order_id = UUID(receipt.rsplit("/", 1)[-1])
        slot_id = self.create_slot(specialist_id)
        self.confirm_order(person, f"/checkout/slots/{slot_id}", credit_id=str(order_id))
        self.advance_slot(slot_id, finished=True)

        remove = f"/admin/accounts/{specialist_id}/remove"
        blocked = self.post(
            specialist, "/account/settings/close", "/account",
            current_password=self.demo_password, confirmed="yes",
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.post(admin, remove, "/admin", confirmed="yes").status_code, 409)
        self.assertEqual(self.post(
            admin, remove, "/admin", confirmed="yes", refund_courses="yes", expected_unused_visits=3,
        ).status_code, 409)

        with db.connect() as connection:
            fund_id, amount, before = connection.execute(
                """
                SELECT f.id, e.amount_cents, f.balance_cents FROM course_funding_entries AS e
                JOIN sponsor_funds AS f ON f.id = e.fund_id WHERE e.order_id = %s
                """,
                (order_id,),
            ).fetchone()
        self.assertEqual(amount, 3600)
        fields = {"confirmed": "yes", "refund_courses": "yes", "expected_unused_visits": 2}
        self.assertEqual(self.post(admin, remove, "/admin", **fields).status_code, 303)
        self.assertEqual(self.post(admin, remove, "/admin", **fields).status_code, 409)
        self.assertEqual(specialist.get("/account").location, "/login")
        self.assertIn("40 €", person.get(receipt).get_data(as_text=True))
        self.assertIn("Възстановени посещения: 2", person.get("/checkout/courses").get_data(as_text=True))
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT unused_visits, participant_cents FROM course_refunds WHERE order_id = %s", (order_id,),
            ).fetchone(), (2, 4000))
            self.assertEqual(connection.execute(
                "SELECT amount_cents FROM net_course_funding_entries WHERE order_id = %s", (order_id,),
            ).fetchone(), (1200,))
            self.assertEqual(connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE id = %s", (fund_id,),
            ).fetchone(), (before + 2400,))
