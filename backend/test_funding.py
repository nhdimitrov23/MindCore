import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from backend import db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class SponsorFundingTests(DatabaseTestCase):
    def setUp(self):
        with db.connect() as connection:
            connection.execute("DELETE FROM sponsor_contributions")
            connection.execute("UPDATE sponsor_funds SET balance_cents = %s", (db.DEMO_FUND_CENTS,))

    def login(self, email=db.DEMO_SPONSOR_EMAIL):
        client = app.test_client()
        response = client.post("/login", data={
            "email": email,
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)
        return client

    def contribution_form(self, client, amount="12,50"):
        response = client.get("/sponsor/funding/new?lang=en")
        self.assertEqual(response.status_code, 200)
        field = re.search(r'name="contribution_id" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(field)
        return {
            "amount": amount,
            "contribution_id": field[1],
            "csrf_token": form_token(response),
        }

    def balance(self):
        with db.connect() as connection:
            return connection.execute(
                """
                SELECT f.balance_cents FROM sponsor_funds AS f
                JOIN accounts AS a ON a.id = f.sponsor_id WHERE a.email = %s
                """,
                (db.DEMO_SPONSOR_EMAIL,),
            ).fetchone()[0]

    def test_checkout_deduplicates_retries_and_concurrent_completion(self):
        sponsor = self.login()
        fields = self.contribution_form(sponsor)
        first = sponsor.post("/sponsor/funding/new?lang=en", data=fields)
        retry = sponsor.post("/sponsor/funding/new?lang=en", data={**fields, "amount": "200"})
        self.assertEqual((first.status_code, retry.status_code), (303, 303))
        self.assertEqual(first.location, retry.location)

        clients = [sponsor, self.login()]
        reviews = [client.get(first.location) for client in clients]
        self.assertIn("Review contribution", reviews[0].get_data(as_text=True))
        self.assertEqual(self.balance(), db.DEMO_FUND_CENTS)

        barrier = Barrier(2)

        def finish(index):
            token = form_token(reviews[index])
            barrier.wait(timeout=10)
            return clients[index].post(first.location, data={"outcome": "credited", "csrf_token": token})

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(finish, range(2)))
        self.assertEqual([response.status_code for response in outcomes], [303, 303])
        self.assertIn("Contribution added", sponsor.get(first.location).get_data(as_text=True))
        self.assertIn("Credited", sponsor.get("/sponsor?lang=en").get_data(as_text=True))
        self.assertEqual(self.balance(), db.DEMO_FUND_CENTS + 1_250)

        with db.connect() as connection:
            self.assertEqual(
                connection.execute("SELECT status, amount_cents FROM sponsor_contributions").fetchall(),
                [("credited", 1_250)],
            )

    def test_failed_or_cancelled_payments_cannot_later_be_credited(self):
        sponsor = self.login()
        for outcome, heading in (("declined", "Demo payment declined"), ("cancelled", "Contribution cancelled")):
            with self.subTest(outcome=outcome):
                fields = self.contribution_form(sponsor)
                checkout = sponsor.post("/sponsor/funding/new?lang=en", data=fields).location
                token = form_token(sponsor.get(checkout))
                self.assertEqual(sponsor.post(checkout, data={"outcome": outcome}).status_code, 400)
                self.assertEqual(sponsor.post(checkout, data={"outcome": outcome, "csrf_token": token}).status_code, 303)
                sponsor.post(checkout, data={"outcome": "credited", "csrf_token": token})
                self.assertIn(heading, sponsor.get(checkout).get_data(as_text=True))
        self.assertEqual(self.balance(), db.DEMO_FUND_CENTS)

    def test_amount_validation_and_receipt_ownership(self):
        sponsor = self.login()
        fields = self.contribution_form(sponsor)
        for amount in ("0", "-10", "2.001"):
            invalid = sponsor.post("/sponsor/funding/new?lang=en", data={**fields, "amount": amount})
            self.assertEqual(invalid.status_code, 400)
        checkout = sponsor.post("/sponsor/funding/new?lang=en", data=fields).location

        second_email = "other-sponsor@mind-core.example"
        with db.connect() as connection:
            sponsor_id = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash, status)
                VALUES (%s, 'Other sponsor', 'sponsor', %s, 'active')
                RETURNING id
                """,
                (second_email, db.hash_password(self.demo_password)),
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (%s, 0)", (sponsor_id,)
            )
        other = self.login(second_email)
        self.assertEqual(other.get(checkout).status_code, 404)
        self.assertEqual(other.post(checkout, data={
            "outcome": "credited",
            "csrf_token": form_token(other.get("/sponsor")),
        }).status_code, 404)
        self.assertEqual(self.login("person@mind-core.example").get(checkout).status_code, 403)
        self.assertEqual(self.balance(), db.DEMO_FUND_CENTS)
