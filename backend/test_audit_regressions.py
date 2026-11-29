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

    def test_closed_course_releases_approved_holds_and_unblocks_pending_replacements(self):
        admin = self.login("audit-admin@mind-core.example")
        old_specialist, specialist = self.account("specialist", "retiring-provider")
        new_specialist, _ = self.account("specialist", "replacement-provider")
        person_id, person = self.account("person", "retired-support")
        pending_id, pending_person = self.account("person", "pending-support")
        old_course, new_course = (
            self.publish_course(admin, provider, title)
            for provider, title in ((old_specialist, "Стар демо пакет"), (new_specialist, "Нов демо пакет"))
        )
        code = self.approve_support(admin, person, person_id, old_course, "50")
        pending = self.post(
            pending_person, "/checkout/support", "/checkout/courses", option=old_course, budget="50",
        )
        self.assertEqual(pending.status_code, 303)
        with db.connect() as connection:
            self.assertEqual(slots.reserved_draw_budget(connection), 1400)
            self.assertTrue(support.has_active_offer(connection, person_id))

        closed = self.post(specialist, "/account/settings/close", "/account",
                           current_password=self.demo_password, confirmed="yes")
        self.assertEqual(closed.status_code, 303)
        with db.connect() as connection:
            self.assertEqual(slots.reserved_draw_budget(connection), 0)
            self.assertFalse(support.has_active_offer(connection, person_id))
            requests = connection.execute(
                """
                SELECT status, course_unavailable_at IS NOT NULL FROM participant_support_requests
                WHERE person_id IN (%s, %s) ORDER BY id
                """, (person_id, pending_id),
            ).fetchall()
            self.assertEqual(requests, [("approved", True), ("pending", True)])

        for client in (person, pending_person):
            self.assertIn("Пакетът вече не е достъпен", client.get("/checkout/courses").get_data(as_text=True))
            self.assertEqual(self.post(
                client, "/checkout/support", "/checkout/courses", option=new_course, budget="50",
            ).status_code, 303)

        # An explicitly retired code stays unavailable even if a provider is restored out of band.
        with db.connect() as connection:
            connection.execute("UPDATE accounts SET status = 'active' WHERE id = %s", (old_specialist,))
        self.assertEqual(prepare_checkout(person, f"/checkout/courses/{old_course}", discount=code)[0].status_code, 409)

    def publish_course(self, admin, provider, title):
        response = self.post(
            admin, "/admin/checkout/courses", "/admin/checkout", title=title,
            specialist_id=provider, session_count=2, discount_percent=20,
        )
        self.assertEqual(response.status_code, 303)
        with db.connect() as connection:
            return connection.execute(
                "SELECT id FROM session_courses WHERE specialist_id = %s AND title = %s", (provider, title),
            ).fetchone()[0]

    def test_participant_closure_requires_resolution_and_split_refund_balances(self):
        admin = self.login("audit-admin@mind-core.example")
        specialist_id, _ = self.account("specialist", "split-provider")
        person_id, person = self.account("person", "split-participant")
        course_id = self.publish_course(admin, specialist_id, "Демо разделен пакет")
        code = self.approve_support(admin, person, person_id, course_id, "31.99")
        receipt = self.confirm_order(person, f"/checkout/courses/{course_id}", discount=code)
        order_id = UUID(receipt.rsplit("/", 1)[-1])
        slot_id = self.create_slot(specialist_id)
        consumed_url = self.confirm_order(person, f"/checkout/slots/{slot_id}", credit_id=str(order_id))
        self.advance_slot(slot_id, finished=True)

        self.assertIn("Неизползвани предплатени посещения: <strong>1</strong>", person.get(
            "/account"
        ).get_data(as_text=True))
        self.assertEqual(self.post(
            person, "/account/settings/close", "/account", current_password=self.demo_password, confirmed="yes",
        ).status_code, 409)
        self.assertEqual(person.get("/account").status_code, 200)
        remove = f"/admin/accounts/{person_id}/remove"
        self.assertEqual(self.post(admin, remove, "/admin", confirmed="yes").status_code, 409)

        path = f"/admin/accounts/{person_id}/refund-courses"
        self.assertEqual(self.post(
            admin, path, "/admin", confirmed="yes", expected_unused_visits=2,
        ).status_code, 409)
        fields = {"confirmed": "yes", "expected_unused_visits": 1}
        self.assertEqual(self.post(admin, path, "/admin", **fields).status_code, 303)
        self.assertEqual(self.post(admin, path, "/admin", **fields).status_code, 409)
        self.assertIn("Възстановени посещения", person.get(receipt).get_data(as_text=True))
        self.assertEqual(self.post(
            person, "/account/settings/close", "/account", current_password=self.demo_password, confirmed="yes",
        ).status_code, 303)
        self.assertEqual(person.get("/account").location, "/login")
        with db.connect() as connection:
            paid_visit, = connection.execute(
                "SELECT specialist_cents FROM participant_orders WHERE id = %s",
                (UUID(consumed_url.rsplit("/", 1)[-1]),),
            ).fetchone()
            participant, sponsor = connection.execute(
                """
                SELECT r.participant_cents, sum(f.amount_cents) FROM course_refunds AS r
                JOIN course_funding_refunds AS f ON f.order_id = r.order_id
                WHERE r.order_id = %s GROUP BY r.order_id
                """,
                (order_id,),
            ).fetchone()
            self.assertEqual((paid_visit, participant, sponsor), (3200, 1600, 1600))
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM unused_course_orders WHERE id = %s", (order_id,),
            ).fetchone())

    def test_history_pages_show_only_the_signed_in_participants_past_appointments(self):
        specialist_id, _ = self.account("specialist", "history-provider")
        person_id, person = self.account("person", "history-participant")
        _, other = self.account("person", "history-other")
        next_slot = self.create_slot(specialist_id)
        with db.connect() as connection:
            upcoming_id, = connection.execute(
                """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                VALUES (%s, %s, 4000, 4000) RETURNING id
                """, (next_slot, person_id),
            ).fetchone()
            past = connection.execute(
                """
                WITH inserted AS (
                    INSERT INTO slots (specialist_id, starts_at, ends_at, kind, cancelled_at)
                    SELECT %s, now() - day * interval '1 day', now() - day * interval '1 day' + interval '1 hour',
                           'standard', CASE WHEN day = 1 THEN now() - interval '2 days' END
                    FROM generate_series(1, 22) AS day RETURNING id, starts_at
                )
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                SELECT id, %s, 4000, 4000 FROM inserted ORDER BY starts_at DESC RETURNING id
                """, (specialist_id, person_id),
            ).fetchall()
        dashboard = person.get("/slots").get_data(as_text=True)
        self.assertEqual(dashboard.count("Резервация № "), 1)
        self.assertIn(f"Резервация № {upcoming_id}</p>", dashboard)
        self.assertIn('href="/slots/history"', dashboard)

        first = person.get("/slots/history").get_data(as_text=True)
        second = person.get("/slots/history?page=2").get_data(as_text=True)
        self.assertEqual(first.count("Резервация № "), 20)
        self.assertEqual(second.count("Резервация № "), 2)
        self.assertIn("Отменен от специалиста", first)
        self.assertIn(f"Резервация № {past[0][0]}</p>", first)
        self.assertIn(f"Резервация № {past[-1][0]}</p>", second)
        self.assertNotIn(f"Резервация № {upcoming_id}</p>", first)
        self.assertIn('rel="next"', first)
        self.assertIn('rel="prev"', second)
        self.assertNotIn('rel="next"', second)
        self.assertEqual(person.get("/slots/history?page=0").status_code, 400)
        self.assertIn("Все още нямате минали резервации", other.get("/slots/history").get_data(as_text=True))
