from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

from backend import auth, db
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
                    SELECT %s, %s, %s, %s, password_hash FROM accounts WHERE email = 'person@mind-core.example'
                    ON CONFLICT (email) DO NOTHING
                    """,
                    (f"{handle}@mind-core.example", handle, role, "pending" if handle == "pending" else "active"),
                )
        self.start = (datetime.now(UTC) + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)

    def login(self, handle, password=None):
        client = app.test_client()
        response = self.post(client, "/login", "/login", email=f"{handle}@mind-core.example",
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
        fields = dict(email="student@mind-core.example", password=password, adult_attestation="yes",
                      role="volunteer", display_name="Демо Доброволец", expertise="Демо Достъпност",
                      background="Демо опит с документи", availability="evenings")
        self.assertEqual(self.post(client, "/signup", "/signup", **{**fields, "availability": "unknown"}).status_code, 400)
        self.assertEqual(self.post(client, "/signup", "/signup", **fields).status_code, 303)
        student = self.login("student", password)
        volunteer_page = student.get("/volunteer").get_data(as_text=True)
        self.assertIn("Очаква преглед", volunteer_page)
        self.assertNotIn('href="/matching/requests"', volunteer_page)
        self.assertNotIn('href="/matching/requests"', student.get("/account").get_data(as_text=True))
        self.assertEqual(student.get("/checkout/courses").status_code, 200)
        self.assertEqual(self.post(student, "/volunteer/listing", "/account", listed="yes").status_code, 403)
        self.assertEqual(self.appointment(student).status_code, 403)
        with db.connect() as connection:
            application = connection.execute(
                """
                SELECT v.id, a.role FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
                WHERE a.email = 'student@mind-core.example'
                """
            ).fetchone()
        self.assertEqual(application[1], "person")
        admin = self.login("admin")
        self.assertEqual(self.post(admin, f"/admin/volunteers/{application[0]}/review", "/admin",
                                   decision="approve").status_code, 303)
        self.assertIn('href="/matching/requests"', student.get("/volunteer").get_data(as_text=True))
        self.assertIn('href="/matching/requests"', student.get("/account").get_data(as_text=True))
        directory = "/therapists?profile=volunteer"
        self.assertNotIn("Демо Достъпност", student.get(directory).get_data(as_text=True))
        self.assertEqual(self.post(student, "/volunteer/listing", "/volunteer", listed="yes").status_code, 303)
        page = app.test_client().get(directory).get_data(as_text=True)
        self.assertIn("Демо Доброволец", page)
        self.assertIn("Демо Достъпност", page)
        self.assertNotIn("Демо опит с документи", page)
        self.assertNotIn("student@mind-core.example", page)
        self.assertEqual(self.appointment(student).status_code, 403)
        self.assertEqual(self.post(student, "/volunteer/listing", "/volunteer", listed="no").status_code, 303)
        self.assertNotIn("Демо Достъпност", student.get(directory).get_data(as_text=True))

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

    def test_private_support_requests_issue_account_bound_codes_without_overspending(self):
        participants = {handle: self.login(handle) for handle in ("person", "other", "third")}
        admin = self.login("admin")
        therapist = self.login("specialist")
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 6000 WHERE sponsor_id IS NOT NULL")
            course_id = connection.execute(
                """
                INSERT INTO session_courses (specialist_id, title, session_count, discount_percent)
                SELECT id, 'Демо пакет', 4, 20 FROM accounts WHERE email = 'specialist@mind-core.example'
                RETURNING id
                """
            ).fetchone()[0]
            other_course_id = connection.execute(
                """
                INSERT INTO session_courses (specialist_id, title, session_count, discount_percent)
                SELECT id, 'Друг пакет', 4, 20 FROM accounts WHERE email = 'specialist@mind-core.example'
                RETURNING id
                """
            ).fetchone()[0]
        apply = "/checkout/support"
        courses = "/checkout/courses"
        self.assertEqual(self.post(therapist, apply, "/account", option="first_session", budget="1").status_code, 403)
        self.assertEqual(self.post(participants["person"], apply, courses, option="first_session", budget="0").status_code, 400)
        for handle, option, budget in (("person", "first_session", "1"), ("other", course_id, "108"),
                                        ("third", course_id, "108")):
            self.assertEqual(self.post(participants[handle], apply, courses, option=option, budget=budget).status_code, 303)
        self.assertEqual(self.post(participants["person"], apply, "/account", option="first_session", budget="1").status_code, 409)
        self.assertEqual(self.post(participants["person"], "/checkout/draw", "/account", action="join").status_code, 404)
        with db.connect() as connection:
            requests = connection.execute(
                """
                SELECT r.id, split_part(a.email, '@', 1)
                FROM participant_support_requests AS r JOIN accounts AS a ON a.id = r.person_id
                ORDER BY r.submitted_at, r.id
                """
            ).fetchall()
        self.assertEqual([handle for _, handle in requests], ["person", "other", "third"])
        paths = {handle: f"/admin/checkout/support/{request_id}/review" for request_id, handle in requests}
        admin_page = admin.get("/admin/checkout").get_data(as_text=True)
        self.assertLess(admin_page.index(paths["other"]), admin_page.index(paths["third"]))
        self.assertEqual(self.post(participants["other"], paths["person"], "/account", decision="approve").status_code, 403)
        self.assertEqual(self.post(admin, paths["person"], "/admin/checkout", decision="approve").status_code, 303)
        self.assertEqual(self.post(admin, paths["person"], "/admin/checkout", decision="approve").status_code, 409)

        # Two active reviews share the same login cookie so they do not revoke one another.
        cookie = admin.get_cookie(auth.COOKIE_NAME)
        if cookie is None:
            self.fail("An admin session cookie is required.")
        start = Barrier(2)
        def approve(handle):
            reviewer = app.test_client()
            reviewer.set_cookie(cookie.key, cookie.value)
            token = form_token(reviewer.get("/admin/checkout"))
            start.wait(timeout=10)
            return reviewer.post(paths[handle], data={"csrf_token": token, "decision": "approve"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(zip(("other", "third"), pool.map(approve, ("other", "third"))))
        self.assertEqual(sorted(results.values()), [303, 409])
        approved = next(handle for handle, status in results.items() if status == 303)
        pending = next(handle for handle, status in results.items() if status == 409)
        self.assertEqual(self.post(admin, paths[pending], "/admin/checkout", decision="decline").status_code, 303)
        self.assertIn("Заявката е отказана", participants[pending].get(courses).get_data(as_text=True))

        with db.connect() as connection:
            offers = dict(connection.execute(
                """
                SELECT split_part(a.email, '@', 1), p.code FROM checkout_promotions AS p
                JOIN accounts AS a ON a.id = p.person_id
                """
            ).fetchall())
            self.assertEqual(set(offers), {"person", approved})
            self.assertEqual(connection.execute("SELECT sum(balance_cents) FROM sponsor_funds").fetchone(), (6000,))
        voucher, discount = offers["person"], offers[approved]
        self.assertEqual(
            self.post(participants["person"], apply, "/account", option=course_id, budget="108").status_code, 409
        )
        self.assertNotIn(voucher, participants[pending].get(courses).get_data(as_text=True))
        self.assertNotIn(discount, self.login("sponsor").get("/slots").get_data(as_text=True))
        self.assertEqual(self.appointment(therapist).status_code, 303)
        with db.connect() as connection:
            slot_id = connection.execute("SELECT id FROM slots WHERE starts_at = %s", (self.start,)).fetchone()[0]

        checkout_path = f"/checkout/slots/{slot_id}"
        self.assertEqual(prepare_checkout(participants[approved], checkout_path, voucher=voucher)[0].status_code, 409)
        page, quote = prepare_checkout(participants["person"], checkout_path, voucher=voucher)
        self.assertIn("Плати 1 €", page.get_data(as_text=True))
        self.assertEqual(participants["person"].post("/checkout/confirm", data=quote).status_code, 303)
        self.assertEqual(
            self.post(participants["person"], apply, "/account", option=course_id, budget="108").status_code, 303
        )
        wrong_course = f"/checkout/courses/{other_course_id}"
        self.assertEqual(prepare_checkout(participants[approved], wrong_course, discount=discount)[0].status_code, 409)
        page, quote = prepare_checkout(participants[approved], f"/checkout/courses/{course_id}", discount=discount)
        self.assertIn("Плати 108 €", page.get_data(as_text=True))
        self.assertEqual(participants[approved].post("/checkout/confirm", data=quote).status_code, 303)
        with db.connect() as connection:
            self.assertEqual(connection.execute("SELECT sum(balance_cents) FROM sponsor_funds").fetchone(), (0,))
            self.assertEqual(connection.execute(
                "SELECT person_charge_cents, specialist_payment_cents FROM bookings WHERE slot_id = %s", (slot_id,)
            ).fetchone(), (100, 4000))
