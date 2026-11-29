from datetime import UTC, datetime, timedelta
from unittest import TestCase

from backend import checkout, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class CheckoutPriceTests(TestCase):
    def test_ordinary_sessions_and_packages_have_no_checkout_fee(self):
        for mode, item, total in (
            ("slot", {"kind": "standard"}, 4_000),
            ("slot", {"kind": "reduced"}, 2_000),
            ("course", {"session_count": 4, "discount_percent": 20}, 12_800),
        ):
            with self.subTest(mode=mode, item=item):
                price = checkout.calculate_price(
                    None, 1, mode, {"specialist_id": 2, **item}, checkout.Selection()
                )
                self.assertEqual((price.charge, price.fee), (total, 0))


class ParticipantCheckoutTests(DatabaseTestCase):
    def setUp(self):
        with db.connect() as connection:
            for table in ("course_funding_entries", "participant_orders", "funding_entries", "bookings", "slots",
                          "checkout_promotions", "session_courses"):
                connection.execute("DELETE FROM " + table)
            connection.execute("UPDATE sponsor_funds SET balance_cents = CASE WHEN sponsor_id IS NULL THEN 0 ELSE 40000 END")
            for role in ("admin", "other"):
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, status, password_hash)
                    SELECT %s, %s, %s, 'active', password_hash FROM accounts WHERE email = 'person@mind-core.example'
                    ON CONFLICT (email) DO NOTHING
                    """,
                    (f"{role}@mind-core.example", role, "admin" if role == "admin" else "person"),
                )
            self.specialist_id = connection.execute("SELECT id FROM accounts WHERE role = 'specialist'").fetchone()[0]
        self.person = self.login("person")
        self.admin = self.login("admin")
        self.start = datetime.now(UTC) + timedelta(days=3)

    def login(self, handle):
        client = app.test_client()
        page = client.get("/login")
        response = client.post("/login", data={
            "csrf_token": form_token(page),
            "email": f"{handle}@mind-core.example",
            "password": self.demo_password,
        })
        self.assertEqual(response.status_code, 303)
        return client

    def issue(self, code, kind="discount", **options):
        response = self.admin.post("/admin/checkout/promotions", data={
            "csrf_token": form_token(self.admin.get("/admin/checkout")),
            "code": code, "kind": kind, "email": "person@mind-core.example", **options,
        })
        self.assertEqual(response.status_code, 303)

    def publish_slot(self, kind="standard", offset=0):
        start = self.start + timedelta(hours=offset * 2)
        with db.connect() as connection:
            return connection.execute(
                "INSERT INTO slots (specialist_id, starts_at, ends_at, kind) VALUES (%s, %s, %s, %s) RETURNING id",
                (self.specialist_id, start, start + timedelta(hours=1), kind),
            ).fetchone()[0]

    def checkout(self, path, **selection):
        response, fields = prepare_checkout(self.person, path, **selection)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return fields

    def payment(self, fields, outcome="credited"):
        return self.person.post("/checkout/confirm", data={**fields, "outcome": outcome})

    def balance(self):
        with db.connect() as connection:
            return connection.execute("SELECT sum(balance_cents) FROM sponsor_funds").fetchone()[0]

    def test_first_voucher_requires_checkout_and_is_only_used_on_success(self):
        self.issue("FIRST-DEMO", "voucher")
        first = self.publish_slot()
        path = f"/checkout/slots/{first}"
        response = self.person.post(f"/slots/{first}/reserve", data={
            "csrf_token": form_token(self.person.get("/slots")),
        })
        self.assertEqual(response.location, path)
        self.assertIn("40 €", prepare_checkout(self.person, path)[0].get_data(as_text=True))

        declined = self.payment(self.checkout(path, voucher="first-demo"), "declined")
        self.assertEqual(declined.status_code, 303)
        self.assertEqual(self.balance(), 40000)
        paid_quote = self.checkout(path, voucher="FIRST-DEMO")
        approved = self.payment(paid_quote)
        self.assertEqual(approved.status_code, 303)
        self.assertEqual(self.payment(paid_quote).location, approved.location)
        self.assertEqual(self.balance(), 36000)

        self.issue("SECOND-DEMO", "voucher")
        second = self.publish_slot(offset=1)
        self.assertEqual(
            prepare_checkout(self.person, f"/checkout/slots/{second}", voucher="SECOND-DEMO")[0].status_code, 409
        )
        with db.connect() as connection:
            self.assertEqual(
                connection.execute("SELECT person_charge_cents, specialist_payment_cents FROM bookings").fetchall(),
                [(100, 4000)],
            )
            self.assertEqual(
                connection.execute("SELECT platform_fee_cents FROM participant_orders WHERE status = 'credited'").fetchone(),
                (100,),
            )

        therapist = self.login("specialist")
        self.assertEqual(therapist.post(f"/slots/{first}/cancel", data={
            "csrf_token": form_token(therapist.get("/slots")), "confirmed": "yes",
        }).status_code, 303)
        self.assertEqual(self.balance(), 40000)
        self.assertEqual(
            self.payment(self.checkout(f"/checkout/slots/{second}", voucher="FIRST-DEMO")).status_code, 303
        )
        self.assertEqual(self.balance(), 36000)

    def test_discount_is_assigned_scope_checked_and_redeemed_once(self):
        self.issue("SESSION-25", scope="session", discount_percent=25)
        first = self.publish_slot()
        other = self.login("other")
        path = f"/checkout/slots/{first}"
        self.assertEqual(prepare_checkout(other, path, discount="SESSION-25")[0].status_code, 409)
        fields = self.checkout(path, discount="SESSION-25")
        self.assertEqual(other.post("/checkout/confirm", data={
            **fields, "csrf_token": form_token(other.get("/slots")),
        }).status_code, 404)
        self.assertEqual(self.payment(fields).status_code, 303)
        self.assertEqual(self.balance(), 39000)
        second = self.publish_slot(offset=1)
        self.assertEqual(prepare_checkout(self.person, f"/checkout/slots/{second}", discount="SESSION-25")[0].status_code, 409)
        with db.connect() as connection:
            self.assertEqual(
                connection.execute("SELECT person_charge_cents, specialist_payment_cents FROM bookings").fetchone(),
                (3000, 4000),
            )
            self.assertEqual(
                connection.execute("SELECT platform_fee_cents FROM participant_orders WHERE status = 'credited'").fetchone(),
                (0,),
            )

    def test_an_existing_draw_discount_keeps_its_limit(self):
        with db.connect() as connection:
            connection.execute("INSERT INTO funding_draws (week_start, completed_at) VALUES ('2020-01-06', now())")
            connection.execute(
                """
                INSERT INTO checkout_promotions (
                    code, person_id, kind, scope, discount_percent, payer, active_until, draw_week, draw_budget_cents
                )
                SELECT 'DRAW-OLD', id, 'discount', 'session', 25, 'sponsor', now() + interval '1 day',
                       '2020-01-06', 600
                FROM accounts WHERE email = 'person@mind-core.example'
                """
            )
        self.assertIn("DRAW-OLD", self.person.get("/checkout/courses").get_data(as_text=True))
        path = f"/checkout/slots/{self.publish_slot()}"
        review, fields = prepare_checkout(self.person, path, discount="DRAW-OLD")
        self.assertIn("Плати 34 €", review.get_data(as_text=True))
        self.assertEqual(self.payment(fields).status_code, 303)
        self.assertEqual(self.balance(), 39400)

    def test_course_uses_better_discount_and_credits_return_on_cancellation(self):
        published = self.admin.post("/admin/checkout/courses", data={
            "csrf_token": form_token(self.admin.get("/admin/checkout")), "specialist_id": self.specialist_id,
            "title": "Пакет от четири", "session_count": 4, "discount_percent": 20,
        })
        self.assertEqual(published.status_code, 303)
        with db.connect() as connection:
            course_id = connection.execute("SELECT id FROM session_courses").fetchone()[0]
        self.issue("COURSE-10", scope="course", discount_percent=10)
        self.issue("COURSE-30", scope="course", discount_percent=30)
        course = f"/checkout/courses/{course_id}"
        lower = prepare_checkout(self.person, course, discount="COURSE-10")[0]
        self.assertIn("128 €", lower.get_data(as_text=True))
        self.assertIn("Кодът остава наличен", lower.get_data(as_text=True))

        quote = self.checkout(course, discount="COURSE-30")
        order = self.payment(quote)
        self.assertEqual(order.status_code, 303)
        self.assertEqual(self.payment(quote).location, order.location)
        self.assertEqual(self.balance(), 38400)
        receipt = self.person.get(order.location).get_data(as_text=True)
        self.assertIn("112 €", receipt)
        self.assertNotIn("Такса на платформата", receipt)
        self.assertIn("Оставащи посещения 4", self.person.get("/checkout/courses").get_data(as_text=True))

        slot_id = self.publish_slot()
        course_order_id = order.location.rsplit("/", 1)[-1]
        selected = self.checkout(f"/checkout/slots/{slot_id}", credit_id=course_order_id)
        self.assertEqual(self.payment(selected).status_code, 400)
        self.assertEqual(self.payment(selected, "use_credit").status_code, 303)
        self.assertEqual(self.balance(), 38400)
        with db.connect() as connection:
            self.assertEqual(
                connection.execute("SELECT person_charge_cents, specialist_payment_cents FROM bookings").fetchone(),
                (0, 3200),
            )
            self.assertEqual(
                connection.execute("SELECT platform_fee_cents FROM participant_orders WHERE booking_id IS NOT NULL").fetchone(),
                (0,),
            )
        self.assertIn("Оставащи посещения 3", self.person.get("/checkout/courses").get_data(as_text=True))

        therapist = self.login("specialist")
        self.assertEqual(therapist.post(f"/slots/{slot_id}/cancel", data={
            "csrf_token": form_token(therapist.get("/slots")), "confirmed": "yes",
        }).status_code, 303)
        self.assertIn("Оставащи посещения 4", self.person.get("/checkout/courses").get_data(as_text=True))
        self.assertEqual(self.balance(), 38400)
