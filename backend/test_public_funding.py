import re
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from backend import db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class PublicFundingTests(DatabaseTestCase):
    def donation_form(self, page, amount):
        html = page.get_data(as_text=True)
        return {
            "csrf_token": form_token(page),
            "contribution_id": re.search(r'name="contribution_id" value="([^"]+)"', html)[1],
            "donation_draft": re.search(r'name="donation_draft" value="([^"]+)"', html)[1],
            "amount": amount,
        }

    def sign_in(self, client, role):
        response = client.post("/login", data={
            "email": f"{role}@mind-core.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)

    def test_cancelled_or_declined_donation_cannot_be_credited_on_retry(self):
        donor = app.test_client()
        for outcome in ("cancelled", "declined"):
            with self.subTest(outcome=outcome):
                fields = self.donation_form(donor.get("/donate"), "5")
                reference = fields["contribution_id"]
                url = donor.post("/donate", data=fields).location
                token = form_token(donor.get(url))
                self.assertEqual(donor.post(url, data={"csrf_token": token, "outcome": outcome}).status_code, 303)
                self.assertEqual(donor.post(url, data={"csrf_token": token, "outcome": "credited"}).status_code, 303)
                with db.connect() as connection:
                    status, = connection.execute(
                        "SELECT status FROM sponsor_contributions WHERE id = %s", (reference,),
                    ).fetchone()
                self.assertEqual(status, outcome)

    def test_public_gifts_share_one_fund_and_cover_a_voucher(self):
        donor = app.test_client()
        with db.connect() as connection:
            connection.execute("UPDATE sponsor_funds SET balance_cents = 0 WHERE sponsor_id IS NOT NULL")
        for amount in ("15", "25"):
            data = self.donation_form(donor.get("/donate"), amount)
            reference = data["contribution_id"]
            review = donor.post("/donate", data=data)
            self.assertEqual(review.status_code, 303)
            self.assertEqual(donor.post("/donate", data={**data, "amount": "100"}).location, review.location)
            with db.connect() as connection:
                entry = connection.execute(
                    "SELECT status, amount_cents FROM sponsor_contributions WHERE id = %s", (reference,),
                ).fetchone()
            self.assertEqual(entry, ("pending", int(amount) * 100))
            checkout = donor.get(review.location)
            self.assertIn('data-funding-checkout', checkout.get_data(as_text=True))
            stranger = app.test_client()
            self.assertEqual(stranger.get(review.location).status_code, 404)
            self.assertEqual(stranger.post(review.location, data={
                "csrf_token": form_token(stranger.get("/donate")), "outcome": "credited",
            }).status_code, 404)
            payment = {"csrf_token": form_token(checkout), "outcome": "credited"}
            self.assertEqual(donor.post(review.location, data=payment).status_code, 303)
            self.assertEqual(donor.post(review.location, data=payment).status_code, 303)
            self.assertIn("Вноската е добавена", donor.get(review.location).get_data(as_text=True))

        start = datetime.now(UTC) + timedelta(days=4)
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT balance_cents FROM sponsor_funds WHERE sponsor_id IS NULL"
            ).fetchone(), (4000,))
            slot_id, = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                SELECT id, %s, %s, 'standard' FROM accounts WHERE email = 'specialist@mind-core.example'
                RETURNING id
                """,
                (start, start + timedelta(hours=1)),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO checkout_promotions (code, person_id, kind, scope, discount_percent, payer, active_until)
                SELECT 'COMMON-FIRST', id, 'voucher', 'session', 100, 'sponsor', now() + interval '7 days'
                FROM accounts WHERE email = 'person@mind-core.example'
                """
            )

        participant = app.test_client()
        self.sign_in(participant, "person")
        _, confirmation = prepare_checkout(participant, f"/checkout/slots/{slot_id}", voucher="COMMON-FIRST")
        self.assertEqual(participant.post("/checkout/confirm", data=confirmation).status_code, 303)
        with db.connect() as connection:
            entry = connection.execute(
                """
                SELECT b.person_charge_cents, e.amount_cents, f.balance_cents
                FROM funding_entries AS e JOIN sponsor_funds AS f ON f.id = e.fund_id
                JOIN bookings AS b ON b.id = e.booking_id
                WHERE f.sponsor_id IS NULL AND b.slot_id = %s
                """,
                (slot_id,),
            ).fetchone()
        self.assertEqual(entry, (100, 4000, 0))

    def test_started_donation_survives_login_and_repeat_form_visits_in_its_browser(self):
        donor, stranger = app.test_client(), app.test_client()
        draft = self.donation_form(donor.get("/donate"), "7")
        other_token = form_token(stranger.get("/donate"))
        self.assertEqual(stranger.post("/donate", data={**draft, "csrf_token": other_token}).status_code, 404)
        started = donor.post("/donate", data=draft)
        self.assertEqual(started.status_code, 303)
        for _ in range(15):
            self.assertEqual(donor.get("/donate").status_code, 200)
        self.sign_in(donor, "person")
        checkout = donor.get(started.location)
        self.assertEqual(checkout.status_code, 200)
        self.assertNotEqual(form_token(checkout), draft["csrf_token"])
        self.assertEqual(stranger.get(started.location).status_code, 404)
        self.assertEqual(donor.post(started.location, data={
            "csrf_token": form_token(checkout), "outcome": "credited",
        }).status_code, 303)
        self.assertIn("Вноската е добавена", donor.get(started.location).get_data(as_text=True))

    def test_partnership_inbox_is_admin_only_and_can_be_resolved(self):
        guest = app.test_client()
        email = "partnership@fictional.example"
        page = guest.get("/contact")
        request = {
            "csrf_token": form_token(page), "email": email, "name": "Тестова компания",
            "interest": "partnership",
        }
        self.assertEqual(guest.post("/contact", data=request).status_code, 303)
        self.assertNotIn(email, guest.get("/contact").get_data(as_text=True))
        self.assertEqual(guest.get("/admin").status_code, 401)
        with db.connect() as connection:
            inquiry_id, = connection.execute(
                "SELECT id FROM partnership_inquiries WHERE email = %s", (email,)
            ).fetchone()
            connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT 'admin@mind-core.example', 'Тестов администратор', 'admin', password_hash
                FROM accounts WHERE email = 'sponsor@mind-core.example'
                """
            )
        url = f"/admin/partnerships/{inquiry_id}/resolve"
        self.assertEqual(guest.post(url, data={"csrf_token": request["csrf_token"]}).status_code, 401)
        admin = app.test_client()
        self.sign_in(admin, "admin")
        inbox = admin.get("/admin")
        self.assertIn(email, inbox.get_data(as_text=True))
        self.assertEqual(admin.post(url, data={"csrf_token": form_token(inbox)}).status_code, 303)
        self.assertNotIn(email, admin.get("/admin").get_data(as_text=True))
        with patch.dict(app.config, PUBLIC_ORIGIN="https://localhost"):
            hosted = guest.get("/donate", base_url="https://localhost")
            self.assertEqual(hosted.status_code, 200)
            self.assertNotIn('name="amount"', hosted.get_data(as_text=True))
