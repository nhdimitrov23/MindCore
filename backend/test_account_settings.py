import secrets
from datetime import UTC, datetime, timedelta

from backend import auth, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class AccountSettingsTests(DatabaseTestCase):
    def make_account(self, role, status="active"):
        email = f"{role}-{secrets.token_hex(6)}@mind-core.example"
        with db.connect() as connection:
            account_id = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, status, password_hash)
                SELECT %s, %s, %s, %s, password_hash FROM accounts
                WHERE email = 'person@mind-core.example'
                RETURNING id
                """,
                (email, email, role, status),
            ).fetchone()[0]
        return account_id, email

    def login(self, client, email, password=None):
        return client.post("/login", data={
            "csrf_token": form_token(client.get("/login")),
            "email": email,
            "password": self.demo_password if password is None else password,
        })

    def settings(self, client, action, **values):
        fields = {"csrf_token": form_token(client.get("/account")), "current_password": self.demo_password}
        return client.post(f"/account/settings/{action}", data={**fields, **values})

    def make_slot(self, specialist, kind, *, day=1):
        start = datetime.now(UTC) + timedelta(days=day)
        with db.connect() as connection:
            return connection.execute(
                "INSERT INTO slots (specialist_id, starts_at, ends_at, kind) VALUES (%s, %s, %s, %s) RETURNING id",
                (specialist, start, start + timedelta(hours=1), kind),
            ).fetchone()[0]

    def test_email_requires_reauthentication_and_revokes_sessions(self):
        account_id, email = self.make_account("person")
        primary, other = app.test_client(), app.test_client()
        guest_page = primary.get("/").get_data(as_text=True)
        self.assertIn('href="/login"', guest_page)
        self.assertNotIn('href="/account"', guest_page)
        self.assertEqual(self.login(primary, email).status_code, 303)
        self.assertEqual(self.login(other, email).status_code, 303)
        nav = primary.get("/").get_data(as_text=True).split("</nav>")[0]
        self.assertIn('href="/account">Моят профил</a>', nav)
        self.assertLess(nav.rindex(">Стани доброволец</a>"), nav.rindex(">Моят профил</a>"))

        self.assertEqual(primary.post("/account/settings/email", data={"email": email}).status_code, 400)
        self.assertEqual(self.settings(primary, "email", email=email, current_password="incorrect").status_code, 403)
        self.assertEqual(self.settings(primary, "email", email="PERSON@mind-core.example").status_code, 409)
        self.assertIn(email, primary.get("/account").get_data(as_text=True))

        new_email = email.replace("@", ".updated@")
        response = self.settings(primary, "email", email=new_email.upper(), account_id="1")
        self.assertEqual((response.status_code, response.location), (303, "/login"))
        self.assertIsNone(primary.get_cookie(auth.COOKIE_NAME))
        self.assertEqual(other.get("/account").location, "/login")
        self.assertEqual(self.login(other, email).status_code, 401)
        self.assertEqual(self.login(other, new_email).status_code, 303)
        with db.connect() as connection:
            self.assertEqual(connection.execute("SELECT email FROM accounts WHERE id = %s", (account_id,)).fetchone(),
                             (new_email,))

    def test_pending_specialist_can_change_password_and_a_sponsor_cannot(self):
        _, email = self.make_account("specialist", "pending")
        primary, other = app.test_client(), app.test_client()
        self.assertEqual(self.login(primary, email).status_code, 303)
        self.assertEqual(self.login(other, email).status_code, 303)
        self.assertIn("Моят профил", primary.get("/").get_data(as_text=True))
        new_password = secrets.token_urlsafe(16)
        invalid = self.settings(primary, "password", new_password=new_password, confirm_password="different")
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn(new_password, invalid.get_data(as_text=True))
        changed = self.settings(primary, "password", new_password=new_password, confirm_password=new_password)
        self.assertEqual(changed.status_code, 303)
        self.assertEqual(other.get("/account").location, "/login")
        self.assertEqual(self.login(other, email).status_code, 401)
        self.assertEqual(self.login(other, email, new_password).status_code, 303)

        sponsor = app.test_client()
        self.assertEqual(self.login(sponsor, "sponsor@mind-core.example").status_code, 303)
        self.assertEqual(sponsor.post("/account/settings/close", data={
            "csrf_token": form_token(sponsor.get("/login")),
            "current_password": self.demo_password,
            "confirmed": "yes",
        }).status_code, 403)

    def test_closure_waits_for_bookings_and_keeps_history(self):
        specialist_id, specialist_email = self.make_account("specialist")
        person_id, person_email = self.make_account("person")
        slot_id = self.make_slot(specialist_id, "specialist_donated")
        with db.connect() as connection:
            connection.execute(
                """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                VALUES (%s, %s, 0, 0)
                """,
                (slot_id, person_id),
            )
        specialist, person, other = app.test_client(), app.test_client(), app.test_client()
        self.assertEqual(self.login(specialist, specialist_email).status_code, 303)
        self.assertEqual(self.login(person, person_email).status_code, 303)
        self.assertEqual(self.login(other, person_email).status_code, 303)
        self.assertEqual(self.settings(person, "close").status_code, 400)
        self.assertEqual(self.settings(person, "close", confirmed="yes").status_code, 409)
        self.assertEqual(self.settings(specialist, "close", confirmed="yes").status_code, 409)
        with db.connect() as connection:
            connection.execute("UPDATE slots SET cancelled_at = now() WHERE id = %s", (slot_id,))
        self.assertEqual(self.settings(person, "close", confirmed="yes").status_code, 303)
        self.assertEqual(self.settings(specialist, "close", confirmed="yes").status_code, 303)
        self.assertEqual(other.get("/account").location, "/login")
        self.assertEqual(self.login(person, person_email).status_code, 401)
        with db.connect() as connection:
            self.assertEqual(connection.execute("SELECT person_id FROM bookings WHERE slot_id = %s", (slot_id,)).fetchone(),
                             (person_id,))
            states = connection.execute(
                "SELECT status FROM accounts WHERE id IN (%s, %s)", (person_id, specialist_id),
            ).fetchall()
        self.assertEqual(states, [("disabled",), ("disabled",)])

    def test_availability_filter_updates_list_and_pins(self):
        available_id, available_email = self.make_account("specialist")
        booked_id, booked_email = self.make_account("specialist")
        unfunded_id, unfunded_email = self.make_account("specialist")
        person_id, _ = self.make_account("person")
        self.make_slot(available_id, "standard")
        booked_slot = self.make_slot(booked_id, "standard")
        self.make_slot(unfunded_id, "sponsored")
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 0")
            connection.execute(
                """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                VALUES (%s, %s, 4000, 4000)
                """,
                (booked_slot, person_id),
            )
            for therapist in (available_id, booked_id, unfunded_id):
                connection.execute(
                    """
                    INSERT INTO account_profiles (account_id, city, office_address, latitude, longitude)
                    VALUES (%s, 'Бургас', 'Примерен кабинет', 42.5, 27.5)
                    """,
                    (therapist,),
                )
        client = app.test_client()
        all_offices = client.get("/therapists?city=Burgas").get_data(as_text=True)
        result = client.get("/therapists?city=Burgas&available=1")
        filtered = result.get_data(as_text=True)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(filtered.count(available_email), all_offices.count(available_email))
        self.assertGreater(filtered.count(available_email), 1)
        for name in (booked_email, unfunded_email):
            self.assertIn(name, all_offices)
            self.assertNotIn(name, filtered)
        self.assertIn('name="available" type="checkbox" value="1" checked', filtered)
        self.assertEqual(client.get("/therapists?available=maybe").status_code, 400)


    def test_burgas_scope_is_enforced_in_catalog_calendar_and_checkout(self):
        local_id, local_email = self.make_account("specialist")
        elsewhere_id, elsewhere_email = self.make_account("specialist")
        _, person_email = self.make_account("person")
        self.make_slot(local_id, "standard")
        outside_slot = self.make_slot(elsewhere_id, "standard")
        with db.connect() as connection:
            for specialist_id, city in ((local_id, "  Burgas  "), (elsewhere_id, "Варна")):
                connection.execute(
                    "INSERT INTO account_profiles (account_id, city) VALUES (%s, %s)",
                    (specialist_id, city),
                )
            day, = connection.execute(
                "SELECT (starts_at AT TIME ZONE 'UTC')::date FROM slots WHERE id = %s", (outside_slot,),
            ).fetchone()
        client = app.test_client()
        for path in ("/therapists?city=Варна", "/therapists/catalog"):
            page = client.get(path).get_data(as_text=True)
            self.assertIn(local_email, page)
            self.assertNotIn(elsewhere_email, page)
            self.assertNotIn('name="city"', page)
        self.assertEqual(client.get(f"/therapists/{elsewhere_id}").status_code, 404)
        signed_in = client.post("/login", data={
            "email": person_email, "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(signed_in.status_code, 303)
        self.assertNotIn(elsewhere_email, client.get(f"/slots?day={day}").get_data(as_text=True))
        self.assertEqual(client.get(f"/checkout/slots/{outside_slot}").status_code, 409)
        self.assertEqual(client.get(f"/schedule-requests/therapists/{elsewhere_id}").status_code, 404)
