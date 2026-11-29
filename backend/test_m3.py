import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from html import escape
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlencode

from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend import db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class MilestoneThreeTests(DatabaseTestCase):
    def setUp(self):
        with db.connect() as connection:
            connection.execute("DELETE FROM participant_orders")
            connection.execute("DELETE FROM funding_entries")
            connection.execute("DELETE FROM bookings")
            connection.execute("DELETE FROM slots")
            connection.execute(
                "UPDATE sponsor_funds SET balance_cents = CASE WHEN sponsor_id IS NULL THEN 0 ELSE %s END",
                (db.DEMO_FUND_CENTS,),
            )
            connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, status, password_hash)
                SELECT 'other-person@mind-core.example', 'Друг участник', role, status, password_hash
                FROM accounts WHERE email = 'person@mind-core.example'
                ON CONFLICT (email) DO NOTHING
                """
            )
            for code, email in (("FIRST-PERSON", "person"), ("FIRST-OTHER", "other-person")):
                connection.execute(
                    """
                    INSERT INTO checkout_promotions (code, person_id, kind, scope, discount_percent, payer, active_until)
                    SELECT %s, id, 'voucher', 'session', 100, 'sponsor', now() + interval '1 day'
                    FROM accounts WHERE email = %s ON CONFLICT (code) DO NOTHING
                    """,
                    (code, f"{email}@mind-core.example"),
                )
        self.start = (datetime.now(UTC) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)

    def login(self, role):
        client = app.test_client()
        response = client.post(
            "/login",
            data={
                "email": f"{role}@mind-core.example",
                "password": self.demo_password,
                "csrf_token": form_token(client.get("/login")),
            },
        )
        self.assertEqual(response.status_code, 303)
        return client

    def publish(self, client, kind, offset=0):
        start = self.start + timedelta(hours=2 * offset)
        if kind == "sponsored":
            # Existing sponsored slots remain usable after publishing this kind is disabled.
            with db.connect() as connection:
                return connection.execute(
                    """
                    INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                    SELECT id, %s, %s, 'sponsored' FROM accounts WHERE email = 'specialist@mind-core.example'
                    RETURNING id
                    """,
                    (start, start + timedelta(hours=1)),
                ).fetchone()[0]
        response = client.post(
            "/slots",
            data={
                "csrf_token": form_token(client.get("/slots")),
                "kind": kind,
                "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
                "ends_at": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(response.status_code, 303)
        with db.connect() as connection:
            return connection.execute("SELECT id FROM slots WHERE starts_at = %s ORDER BY id DESC LIMIT 1", (start,)).fetchone()[0]

    def reserve(self, client, slot_id, query="", voucher="FIRST-PERSON"):
        response = client.post(
            f"/slots/{slot_id}/reserve{query}",
            data={"csrf_token": form_token(client.get("/slots")), "person_charge_cents": 0},
        )
        if response.status_code != 303 or not response.location.startswith("/checkout/"):
            return response
        with db.connect() as connection:
            kind = connection.execute("SELECT kind FROM slots WHERE id = %s", (slot_id,)).fetchone()[0]
        selection = {"voucher": voucher} if kind in ("sponsored", "specialist_donated") else {}
        review, fields = prepare_checkout(client, response.location, **selection)
        return client.post("/checkout/confirm", data=fields) if fields else review

    def race(self, first_id, second_id):
        participants = [self.login("person"), self.login("other-person")]
        attempts = [
            prepare_checkout(client, f"/checkout/slots/{slot_id}", voucher=code)[1]
            for client, slot_id, code in zip(participants, (first_id, second_id), ("FIRST-PERSON", "FIRST-OTHER"))
        ]
        start = Barrier(2)

        def submit(index):
            start.wait(timeout=5)
            return participants[index].post("/checkout/confirm", data=attempts[index])

        with ThreadPoolExecutor(max_workers=2) as pool:
            concurrent = [pool.submit(submit, index) for index in range(2)]
            return [attempt.result(timeout=10) for attempt in concurrent]

    def totals(self):
        with db.connect() as connection:
            return connection.execute(
                """
                SELECT
                    (SELECT sum(balance_cents) FROM sponsor_funds),
                    (SELECT count(*) FROM funding_entries),
                    (SELECT COALESCE(sum(amount_cents), 0) FROM funding_entries),
                    (SELECT count(*) FROM bookings)
                """
            ).fetchone()

    def test_all_types_use_server_rates_and_sponsor_sees_only_totals(self):
        types = ("standard", "reduced", "sponsored", "specialist_donated")
        specialist = self.login("specialist")
        sponsor = self.login("sponsor")
        empty = sponsor.get("/slots").get_data(as_text=True)
        self.assertRegex(empty, r"<dt>Наличност във фонда</dt>\s*<dd>400 €</dd>")
        self.assertRegex(empty, r"<dt>Финансирани резервации</dt>\s*<dd>0</dd>")
        publish_form = specialist.get("/slots").get_data(as_text=True)
        self.assertNotIn('value="sponsored"', publish_form)
        for kind in ("standard", "reduced", "specialist_donated"):
            self.assertIn(f'value="{kind}"', publish_form)

        person = self.login("person")
        published = {kind: self.publish(specialist, kind, offset) for offset, kind in enumerate(types)}
        for kind in ("sponsored", "standard", "reduced"):
            slot_id = published[kind]
            self.assertEqual(self.reserve(person, slot_id).status_code, 303)
        donated = published["specialist_donated"]
        self.assertEqual(person.get(f"/checkout/slots/{donated}").status_code, 404)
        other = self.login("other-person")
        self.assertEqual(prepare_checkout(other, f"/checkout/slots/{donated}")[0].status_code, 409)
        self.assertEqual(self.reserve(other, donated, voucher="FIRST-OTHER").status_code, 303)

        with db.connect() as connection:
            bookings = connection.execute(
                """
                SELECT s.kind, b.person_charge_cents, b.specialist_payment_cents
                FROM bookings b JOIN slots s ON s.id = b.slot_id ORDER BY s.starts_at
                """
            ).fetchall()
        self.assertEqual(bookings, [
            ("standard", 4000, 4000), ("reduced", 2000, 2000),
            ("sponsored", 100, 4000), ("specialist_donated", 100, 0),
        ])
        self.assertEqual(self.totals(), (36_000, 1, 4000, 4))
        dashboard = person.get("/slots").get_data(as_text=True)
        self.assertIn("Сума при резервация", dashboard)
        self.assertNotIn("за специалиста", dashboard)
        self.assertNotIn("Наличност във фонда", dashboard)
        summary = sponsor.get("/slots").get_data(as_text=True)
        self.assertRegex(summary, r"<dt>Наличност във фонда</dt>\s*<dd>360 €</dd>")
        self.assertRegex(summary, r"<dt>Финансирани резервации</dt>\s*<dd>1</dd>")
        self.assertNotIn("Участник", summary)
        self.assertNotIn("person@mind-core.example", summary)
        self.assertEqual(self.reserve(sponsor, slot_id).status_code, 403)

    def test_month_picker_only_lists_slots_after_a_date_is_selected(self):
        self.start = (datetime.now(UTC) + timedelta(days=40)).replace(day=3, hour=21, minute=0, second=0, microsecond=0)
        specialist = self.login("specialist")
        first_slot = self.publish(specialist, "standard")
        second_slot = self.publish(specialist, "standard", offset=1)
        other_day = self.publish(specialist, "reduced", offset=2)
        cancelled = self.publish(specialist, "standard", offset=25)
        with db.connect() as connection:
            connection.execute("UPDATE slots SET cancelled_at = now() WHERE id = %s", (cancelled,))

        participant = self.login("person")
        first_date = self.start.date().isoformat()
        second_date = (self.start + timedelta(days=1)).date().isoformat()
        empty_date = (self.start + timedelta(days=2)).date().isoformat()
        month = first_date[:7]
        picker = participant.get(f"/slots?month={month}").get_data(as_text=True)
        self.assertIn(f'data-date="{first_date}" data-openings="2"', picker)
        self.assertIn(f'data-date="{second_date}" data-openings="1"', picker)
        self.assertIn(f'disabled data-date="{empty_date}"', picker)
        self.assertNotIn(f"/checkout/slots/{first_slot}", picker)
        self.assertNotIn(f"/checkout/slots/{other_day}", picker)

        calendar_url = f"/slots/calendar?month={month}&day={first_date}&kind=standard"
        fragment = participant.get(calendar_url)
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_data(as_text=True)
        self.assertNotIn("<html", html)
        self.assertIn(f'data-date="{first_date}" data-openings="2"', html)
        self.assertIn(f'disabled data-date="{second_date}"', html)
        self.assertIn(f"day={first_date}", html)
        self.assertIn("kind=standard", html)
        self.assertEqual(app.test_client().get(calendar_url).status_code, 401)

        day = participant.get(f"/slots?day={first_date}&kind=standard").get_data(as_text=True)
        self.assertRegex(day, rf'data-date="{first_date}" data-openings="2"[^>]*aria-current="date"')
        self.assertIn(f'disabled data-date="{second_date}"', day)
        self.assertIn(f"/checkout/slots/{first_slot}", day)
        self.assertIn(f"/checkout/slots/{second_slot}", day)
        self.assertNotIn(f"/checkout/slots/{other_day}", day)

        self.assertEqual(self.reserve(participant, second_slot).status_code, 303)
        updated = participant.get(f"/slots?month={month}").get_data(as_text=True)
        self.assertIn(f'data-date="{first_date}" data-openings="1"', updated)

    def test_participant_filters_use_utc_start_and_keep_selection_after_booking(self):
        dsn = os.environ["DATABASE_URL"]
        options = conninfo_to_dict(dsn)["options"] + " -cTimeZone=Europe/Sofia"
        self.enterContext(patch.dict(os.environ, DATABASE_URL=make_conninfo(dsn, options=options)))
        self.start = self.start.replace(hour=22)
        specialist = self.login("specialist")
        matching = self.publish(specialist, "sponsored")
        next_day = self.publish(specialist, "sponsored", 1)
        other_kind = self.publish(specialist, "standard", -1)
        person = self.login("person")
        day = self.start.date().isoformat()
        query = urlencode({"day": day, "kind": "sponsored"})
        reservation = f"/checkout/slots/{matching}?{query}"
        dashboard = person.get(f"/slots?{query}")
        self.assertEqual(dashboard.status_code, 200)
        page = dashboard.get_data(as_text=True)
        self.assertIn(f'data-date="{day}"', page)
        self.assertIn('name="kind" value="sponsored"', page)
        self.assertIn(f'href="{escape(reservation)}"', page)
        self.assertNotIn(f'/checkout/slots/{next_day}', page)
        self.assertNotIn(f'/checkout/slots/{other_kind}', page)

        booked = self.reserve(person, matching, "?" + query)
        self.assertEqual(booked.status_code, 303)
        receipt = person.get(booked.location).get_data(as_text=True)
        self.assertIn("Резервацията е потвърдена", receipt)
        self.assertIn(escape(f"/slots?{query}"), receipt)
        result = person.get(f"/slots?{query}").get_data(as_text=True)
        self.assertIn("Няма свободни часове за избраните филтри.", result)
        self.assertIn(f'data-date="{day}"', result)
        self.assertIn('name="kind" value="sponsored"', result)
        self.assertEqual(self.totals(), (36_000, 1, 4000, 1))

    def test_sponsor_totals_are_scoped_to_the_signed_in_sponsor(self):
        def remove_sponsor(sponsor_id):
            with db.connect() as connection:
                connection.execute("DELETE FROM sponsor_funds WHERE sponsor_id = %s", (sponsor_id,))
                connection.execute("DELETE FROM accounts WHERE id = %s", (sponsor_id,))

        with db.connect() as connection:
            other_sponsor = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT %s, %s, role, password_hash FROM accounts WHERE email = %s
                RETURNING id
                """,
                ("other-sponsor@mind-core.example", "Втори демо спонсор", db.DEMO_SPONSOR_EMAIL),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (%s, 12400)",
                (other_sponsor,),
            )
        self.addCleanup(remove_sponsor, other_sponsor)

        own = self.login("sponsor").get("/slots").get_data(as_text=True)
        other = self.login("other-sponsor").get("/slots").get_data(as_text=True)
        self.assertIn("<dd>400 €</dd>", own)
        self.assertNotIn("<dd>124 €</dd>", own)
        self.assertIn("<dd>124 €</dd>", other)
        self.assertNotIn("<dd>400 €</dd>", other)

    def test_map_only_lists_active_therapists_and_links_to_their_availability(self):
        with db.connect() as connection:
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = %s", ("specialist@mind-core.example",)
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO account_profiles (account_id, city, office_address, latitude, longitude)
                VALUES (%s, 'Бургас', 'Примерен кабинет', 42.50, 27.45)
                """,
                (specialist_id,),
            )
        try:
            guest = app.test_client()
            response = guest.get("/therapists")
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn("Примерен кабинет", page)
            self.assertIn(f"/slots?specialist={specialist_id}", page)
            self.assertNotIn("specialist@mind-core.example", page)
            self.assertEqual(
                guest.get(f"/slots?specialist={specialist_id}").location,
                f"/login?specialist={specialist_id}",
            )
            with db.connect() as connection:
                connection.execute("UPDATE accounts SET status = 'pending' WHERE id = %s", (specialist_id,))
            self.assertNotIn("Примерен кабинет", guest.get("/therapists").get_data(as_text=True))
        finally:
            with db.connect() as connection:
                connection.execute("UPDATE accounts SET status = 'active' WHERE id = %s", (specialist_id,))
                connection.execute("DELETE FROM account_profiles WHERE account_id = %s", (specialist_id,))

    def test_sponsored_booking_combines_active_funds_and_records_each_amount(self):
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 1500 WHERE sponsor_id IS NOT NULL")
            for email, amount, status in (
                ("extra-sponsor@mind-core.example", 2500, "active"),
                ("disabled-sponsor@mind-core.example", 9000, "disabled"),
            ):
                sponsor_id = connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, status, password_hash)
                    SELECT %s, 'Допълнителен спонсор', 'sponsor', %s, password_hash
                    FROM accounts WHERE email = %s
                    RETURNING id
                    """,
                    (email, status, db.DEMO_SPONSOR_EMAIL),
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (%s, %s)",
                    (sponsor_id, amount),
                )
        try:
            specialist = self.login("specialist")
            person = self.login("person")
            first_slot = self.publish(specialist, "sponsored")
            page = person.get(f"/slots?day={self.start.date().isoformat()}").get_data(as_text=True)
            self.assertIn(f"/checkout/slots/{first_slot}", page)
            self.assertEqual(self.reserve(person, first_slot).status_code, 303)
            second_slot = self.publish(specialist, "sponsored", offset=1)
            self.assertEqual(self.reserve(person, second_slot).status_code, 409)
            with db.connect() as connection:
                entries = connection.execute(
                    "SELECT amount_cents FROM funding_entries ORDER BY fund_id"
                ).fetchall()
                balances = connection.execute(
                    "SELECT balance_cents FROM sponsor_funds WHERE sponsor_id IS NOT NULL ORDER BY id"
                ).fetchall()
            self.assertEqual(entries, [(1500,), (2500,)])
            self.assertEqual(balances, [(0,), (0,), (9000,)])
        finally:
            with db.connect() as connection:
                connection.execute("DELETE FROM funding_entries")
                connection.execute(
                    "DELETE FROM sponsor_funds WHERE sponsor_id NOT IN "
                    "(SELECT id FROM accounts WHERE email = %s)",
                    (db.DEMO_SPONSOR_EMAIL,),
                )
                connection.execute(
                    "DELETE FROM accounts WHERE role = 'sponsor' AND email <> %s",
                    (db.DEMO_SPONSOR_EMAIL,),
                )

    def test_participant_can_find_and_book_a_therapist_at_a_specific_time(self):
        specialist = self.login("specialist")
        exact = self.publish(specialist, "reduced")
        other = self.publish(specialist, "reduced", offset=1)
        day = self.start.date().isoformat()
        query = urlencode({"day": day, "time": self.start.strftime("%H:%M")})
        participant = self.login("person")
        page = participant.get(f"/slots?{query}").get_data(as_text=True)
        self.assertIn(f"/checkout/slots/{exact}", page)
        self.assertNotIn(f"/checkout/slots/{other}", page)
        self.assertIn("Специалист и формат", page)
        self.assertNotIn('id="filter-kind"', page)
        with db.connect() as connection:
            first_specialist = connection.execute(
                "SELECT specialist_id FROM slots WHERE id = %s", (exact,)
            ).fetchone()[0]
            alternate_id = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT 'alternate@mind-core.example', 'Друг терапевт', role, password_hash
                FROM accounts WHERE id = %s RETURNING id
                """,
                (first_specialist,),
            ).fetchone()[0]
            alternate = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                SELECT %s, starts_at, ends_at, kind FROM slots WHERE id = %s RETURNING id
                """,
                (alternate_id, exact),
            ).fetchone()[0]
        try:
            selected = participant.get(f"/slots?{query}&specialist={first_specialist}").get_data(as_text=True)
            self.assertIn(f"/schedule-requests/therapists/{first_specialist}?", selected)
            self.assertIn(f"other_than={first_specialist}", selected)
            self.assertNotIn(f"/checkout/slots/{alternate}", selected)
            others = participant.get(f"/slots?{query}&other_than={first_specialist}").get_data(as_text=True)
            self.assertIn(f"/checkout/slots/{alternate}", others)
            self.assertNotIn(f"/checkout/slots/{exact}", others)
            foreign_cancel = specialist.post(f"/slots/{alternate}/cancel", data={
                "csrf_token": form_token(specialist.get("/slots")), "confirmed": "yes",
            })
            self.assertEqual(foreign_cancel.status_code, 404)
        finally:
            with db.connect() as connection:
                connection.execute("DELETE FROM slots WHERE id = %s", (alternate,))
                connection.execute("DELETE FROM accounts WHERE id = %s", (alternate_id,))
        self.assertEqual(participant.get("/slots?time=25:00").status_code, 400)
        self.assertEqual(self.reserve(participant, exact).status_code, 303)
        page = specialist.get("/slots").get_data(as_text=True)
        self.assertIn("Участник", page)
        self.assertIn(self.start.strftime("%d.%m.%Y, %H:%M UTC"), page)

    def test_therapist_cancellation_preserves_booking_and_refunds_once(self):
        therapist = self.login("specialist")
        participant = self.login("person")
        sponsor = self.login("sponsor")
        slot_id = self.publish(therapist, "sponsored")
        self.assertEqual(self.reserve(participant, slot_id).status_code, 303)
        cancel = f"/slots/{slot_id}/cancel"
        participant_fields = {"csrf_token": form_token(participant.get("/slots"))}
        self.assertEqual(participant.post(cancel, data=participant_fields).status_code, 403)
        self.assertEqual(therapist.post(cancel).status_code, 400)
        fields = {
            "csrf_token": form_token(therapist.get("/slots")),
            "confirmed": "yes",
        }
        self.assertEqual(therapist.post(cancel, data=fields).status_code, 303)
        self.assertEqual(therapist.post(cancel, data=fields).status_code, 409)
        page = participant.get("/slots").get_data(as_text=True)
        self.assertIn("Отменен от специалиста", page)
        self.assertNotIn(f"/slots/{slot_id}/reserve", page)
        self.assertRegex(sponsor.get("/slots").get_data(as_text=True),
                         r"<dt>Наличност във фонда</dt>\s*<dd>400 €</dd>")
        self.assertEqual(self.totals(), (40_000, 1, 4000, 1))
        self.assertEqual(self.reserve(participant, slot_id).status_code, 409)
        self.assertNotEqual(self.publish(therapist, "standard"), slot_id)

    def test_two_requests_for_one_sponsored_slot_only_debit_once(self):
        slot_id = self.publish(self.login("specialist"), "sponsored")
        attempts = self.race(slot_id, slot_id)
        self.assertEqual(sorted(attempt.status_code for attempt in attempts), [303, 409])
        self.assertEqual(self.totals(), (36_000, 1, 4000, 1))

    def test_two_different_slots_cannot_overspend_the_same_fund(self):
        specialist = self.login("specialist")
        slots = [self.publish(specialist, "sponsored", offset) for offset in range(2)]
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 4000 WHERE sponsor_id IS NOT NULL")
        attempts = self.race(*slots)
        self.assertEqual(sorted(attempt.status_code for attempt in attempts), [303, 409])
        loser = next(index for index, attempt in enumerate(attempts) if attempt.status_code == 409)
        self.assertIn("Няма достатъчно средства", attempts[loser].get_data(as_text=True))
        self.assertEqual(self.totals(), (0, 1, 4000, 1))
        role, voucher = (("person", "FIRST-PERSON"), ("other-person", "FIRST-OTHER"))[loser]
        person = self.login(role)
        losing_day = (self.start + timedelta(hours=2 * loser)).date().isoformat()
        dashboard = person.get(f"/slots?day={losing_day}").get_data(as_text=True)
        self.assertNotIn(f'href="/checkout/slots/{slots[loser]}', dashboard)
        self.assertIn("Няма достатъчно средства във фонда.", dashboard)
        self.assertEqual(self.reserve(person, slots[loser], voucher=voucher).status_code, 409)
        self.assertEqual(self.totals(), (0, 1, 4000, 1))

    def test_failed_ledger_write_rolls_back_the_booking_and_debit(self):
        slot_id = self.publish(self.login("specialist"), "sponsored")
        with db.connect() as connection:
            connection.execute("ALTER TABLE funding_entries ADD CONSTRAINT reject_test_ledger_write CHECK (amount_cents < 0)")
        try:
            self.assertEqual(self.reserve(self.login("person"), slot_id).status_code, 503)
        finally:
            with db.connect() as connection:
                connection.execute("ALTER TABLE funding_entries DROP CONSTRAINT reject_test_ledger_write")
        self.assertEqual(self.totals(), (40_000, 0, 0, 0))
