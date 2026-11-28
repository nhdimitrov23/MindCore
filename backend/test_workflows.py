from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import patch

from backend import db, offer_draw
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class ReviewAndFundingTests(DatabaseTestCase):
    def setUp(self):
        with db.connect() as connection:
            connection.execute("DELETE FROM auth_attempt_limits")
            for handle, role in (("admin", "admin"), ("other", "person"), ("third", "person"), ("pending", "specialist")):
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, status, password_hash)
                    SELECT %s, %s, %s, %s, password_hash FROM accounts WHERE email = 'person@dead-air.example'
                    ON CONFLICT (email) DO NOTHING
                    """,
                    (f"{handle}@dead-air.example", handle, role, "pending" if handle == "pending" else "active"),
                )
        self.start = (datetime.now(UTC) + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)

    def login(self, handle, password=None):
        client = app.test_client()
        response = self.post(client, "/login", "/login", email=f"{handle}@dead-air.example",
                             password=password or self.demo_password)
        self.assertEqual(response.status_code, 303)
        return client

    def post(self, client, path, form, **data):
        return client.post(path, data={"csrf_token": form_token(client.get(form)), **data})

    def appointment(self, client, **fields):
        return self.post(client, "/slots", "/slots",
                         starts_at=self.start.strftime("%Y-%m-%dT%H:%M"),
                         ends_at=(self.start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), **fields)

    def test_volunteer_signup_uses_participant_permissions_until_approved(self):
        client = app.test_client()
        password = "fictional-volunteer-password"
        fields = dict(email="student@dead-air.example", password=password, age_confirmed="yes",
                      role="volunteer", university="Демо университет", study_year=3)
        self.assertEqual(self.post(client, "/signup", "/signup", **{**fields, "study_year": 7}).status_code, 400)
        self.assertEqual(self.post(client, "/signup", "/signup", **fields).status_code, 303)
        student = self.login("student", password)
        volunteer_page = student.get("/volunteer").get_data(as_text=True)
        self.assertIn("Очаква преглед", volunteer_page)
        self.assertEqual(student.get("/checkout/courses").status_code, 200)
        self.assertEqual(self.post(student, "/volunteer/listing", "/account", listed="yes").status_code, 403)
        self.assertEqual(self.appointment(student).status_code, 403)
        with db.connect() as connection:
            application = connection.execute(
                """
                SELECT v.id, a.role FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
                WHERE a.email = 'student@dead-air.example'
                """
            ).fetchone()
        self.assertEqual(application[1], "person")
        admin = self.login("admin")
        self.assertEqual(self.post(admin, f"/admin/volunteers/{application[0]}/review", "/admin",
                                   decision="approve").status_code, 303)
        directory = "/therapists?profile=volunteer"
        self.assertNotIn("Демо университет", student.get(directory).get_data(as_text=True))
        self.assertEqual(self.post(student, "/volunteer/listing", "/volunteer", listed="yes").status_code, 303)
        page = app.test_client().get(directory).get_data(as_text=True)
        self.assertIn("Демо университет", page)
        self.assertNotIn("student@dead-air.example", page)
        self.assertEqual(self.appointment(student).status_code, 403)
        self.assertEqual(self.post(student, "/volunteer/listing", "/volunteer", listed="no").status_code, 303)
        self.assertNotIn("Демо университет", student.get(directory).get_data(as_text=True))

    def test_specialist_profile_review_publishes_only_the_approved_version(self):
        therapist = self.login("pending")
        admin = self.login("admin")
        fields = dict(display_name="Демо специалист онлайн", city="Бургас", qualification="Чернова едно",
                      delivery="online", office_address="Стар офис", office_directions="Етаж 2", latitude="42.50")
        self.assertEqual(self.post(therapist, "/account", "/account", **fields).status_code, 303)
        with db.connect() as connection:
            specialist_id, outdated = connection.execute(
                "SELECT account_id, id FROM specialist_profile_reviews WHERE details->>'qualification' = 'Чернова едно'"
            ).fetchone()
        self.assertEqual(self.appointment(therapist, delivery="online").status_code, 403)
        self.assertIn("Заявката очаква преглед", therapist.get("/slots").get_data(as_text=True))
        self.assertNotIn(fields["display_name"], app.test_client().get("/therapists").get_data(as_text=True))
        fields["qualification"] = "Одобрена квалификация"
        self.assertEqual(self.post(therapist, "/account", "/account", **fields).status_code, 303)
        review_path = f"/admin/specialists/{specialist_id}/review"
        self.assertEqual(self.post(admin, review_path, "/admin", decision="approve", review_id=outdated).status_code, 409)
        with db.connect() as connection:
            latest = connection.execute(
                "SELECT id FROM specialist_profile_reviews WHERE account_id = %s AND status = 'pending'",
                (specialist_id,),
            ).fetchone()[0]
        self.assertEqual(self.post(admin, review_path, "/admin", decision="approve", review_id=latest).status_code, 303)
        page = app.test_client().get("/therapists?delivery=online").get_data(as_text=True)
        self.assertIn("Одобрена квалификация", page)
        self.assertNotIn("Стар офис", page)
        self.assertNotIn(fields["display_name"],
                         app.test_client().get("/therapists?delivery=in_person").get_data(as_text=True))
        self.assertEqual(self.appointment(therapist, delivery="in_person").status_code, 400)
        self.assertEqual(self.appointment(therapist, delivery="online").status_code, 303)
        self.assertEqual(self.appointment(therapist, kind="sponsored").status_code, 400)
        fields.update(qualification="Непублична редакция", delivery="both", longitude="27.45")
        self.assertEqual(self.post(therapist, "/account", "/account", **fields).status_code, 303)
        self.assertIn("Текущ публичен профил", therapist.get("/account").get_data(as_text=True))
        self.assertNotIn("Непублична редакция", app.test_client().get("/therapists").get_data(as_text=True))
        participant = self.login("other")
        day = self.start.date().isoformat()
        date_marker = f'data-date="{day}" data-openings="1"'
        self.assertIn(date_marker, participant.get(f"/slots/calendar?day={day}&delivery=online").get_data(as_text=True))
        self.assertNotIn(date_marker, participant.get(f"/slots/calendar?day={day}&delivery=in_person").get_data(as_text=True))

    def test_draw_is_once_per_week_budgeted_and_redeemable_on_an_ordinary_slot_and_course(self):
        participants = {handle: self.login(handle) for handle in ("person", "other", "third")}
        therapist = self.login("specialist")
        week = offer_draw.current_week()
        with patch.object(offer_draw, "current_week", return_value=week - timedelta(days=7)):
            for participant in participants.values():
                for _ in range(2):
                    self.assertEqual(self.post(participant, "/checkout/draw", "/account",
                                               action="join").status_code, 303)
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 6000")
            self.assertEqual(connection.execute("SELECT count(*) FROM funding_draw_entries").fetchone()[0], 3)
            self.assertEqual(connection.execute("SELECT count(*) FROM checkout_promotions").fetchone()[0], 0)
        start = Barrier(2)

        def check(participant):
            token = form_token(participant.get("/checkout/courses"))
            start.wait(timeout=10)
            return participant.post("/checkout/draw", data={"csrf_token": token, "action": "check"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(check, list(participants.values())[:2])), [303, 303])
        self.assertEqual(self.appointment(therapist).status_code, 303)
        self.start += timedelta(hours=2)
        self.assertEqual(self.appointment(therapist).status_code, 303)
        with db.connect() as connection:
            awards = connection.execute(
                """
                SELECT p.kind, p.code, split_part(a.email, '@', 1), p.draw_budget_cents
                FROM checkout_promotions AS p JOIN accounts AS a ON a.id = p.person_id ORDER BY p.kind DESC
                """
            ).fetchall()
            slots = connection.execute("SELECT id, specialist_id FROM slots ORDER BY starts_at").fetchall()
            (slot_id, specialist_id), (second_slot_id, _) = slots
            sponsor_id = connection.execute("SELECT sponsor_id FROM sponsor_funds").fetchone()[0]
            course_id = connection.execute(
                """
                INSERT INTO session_courses (specialist_id, title, session_count, discount_percent)
                VALUES (%s, 'Пакет за жребия', 4, 20) RETURNING id
                """,
                (specialist_id,),
            ).fetchone()[0]
        self.assertEqual([(kind, cap) for kind, _, _, cap in awards], [("voucher", 4000), ("discount", 2000)])
        (_, voucher, first, _), (_, discount, second, _) = awards
        self.assertNotEqual(first, second)
        checkout_path = f"/checkout/slots/{slot_id}"
        self.assertEqual(prepare_checkout(participants[second], checkout_path, voucher=voucher)[0].status_code, 409)
        page, quote = prepare_checkout(participants[first], checkout_path, voucher=voucher)
        self.assertIn("Плати 1 €", page.get_data(as_text=True))
        self.assertEqual(participants[first].post("/checkout/confirm", data=quote).status_code, 303)
        page, quote = prepare_checkout(participants[second], f"/checkout/slots/{second_slot_id}", discount=discount)
        self.assertIn("Плати 33 €", page.get_data(as_text=True))
        self.assertEqual(participants[second].post("/checkout/confirm", data=quote).status_code, 303)
        admin = self.login("admin")
        self.assertEqual(self.post(admin, f"/admin/sponsors/{sponsor_id}/budget", "/admin",
                                   direction="subtract", amount="1", reason="Тест").status_code, 409)
        self.assertEqual(self.post(therapist, f"/slots/{second_slot_id}/cancel", "/slots", confirmed="yes").status_code, 303)
        page, quote = prepare_checkout(participants[second], f"/checkout/courses/{course_id}", discount=discount)
        self.assertIn("109 €", page.get_data(as_text=True))
        self.assertEqual(participants[second].post("/checkout/confirm", data=quote).status_code, 303)
        dashboard = therapist.get("/slots").get_data(as_text=True)
        self.assertNotIn("Финансиран", dashboard)
        self.assertNotIn(voucher, dashboard)
        with db.connect() as connection:
            self.assertEqual(connection.execute("SELECT balance_cents FROM sponsor_funds").fetchone(), (0,))
            self.assertEqual(connection.execute(
                "SELECT person_charge_cents, specialist_payment_cents FROM bookings WHERE slot_id = %s", (slot_id,)
            ).fetchone(), (100, 4000))
