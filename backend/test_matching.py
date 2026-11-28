import re
from unittest import TestCase
from unittest.mock import patch

from backend import auth, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class MatchingAccessTests(TestCase):
    def test_guest_is_redirected_and_other_roles_are_denied(self):
        client = app.test_client()
        self.assertEqual(client.get("/matching").location, "/login")
        self.assertEqual(client.get("/matching/requests").location, "/login")
        for role, status in (("sponsor", "active"), ("admin", "active"), ("specialist", "pending")):
            with self.subTest(role=role), patch.object(
                auth, "current_account", return_value=auth.Account(1, "Демо", role, status)
            ):
                self.assertEqual(client.get("/matching").status_code, 403)
                self.assertEqual(client.get("/matching/requests").status_code, 403)


class MatchingDatabaseTests(DatabaseTestCase):
    def login(self, local_part):
        client = app.test_client()
        response = client.post("/login", data={
            "email": f"{local_part}@dead-air.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)
        return client

    def post(self, client, path, **fields):
        return client.post(path, data={"csrf_token": form_token(client.get("/login")), **fields})

    def test_opt_in_requests_and_offer_decisions_are_private(self):
        with db.connect() as connection:
            for local_part in ("helper", "other"):
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, password_hash)
                    SELECT %s, 'Личен демо профил', role, password_hash
                    FROM accounts WHERE email = 'person@dead-air.example'
                    """,
                    (f"{local_part}@dead-air.example",),
                )
            connection.execute(
                """
                UPDATE accounts SET display_name = 'Скрито име на участника'
                WHERE email = 'person@dead-air.example'
                """
            )
            connection.execute(
                """
                INSERT INTO volunteer_applications (account_id, full_name, expertise, background, availability, status)
                SELECT id, 'Демо Доброволец', 'Ориентиране в платформата', 'Демо опит', 'flexible', 'approved'
                FROM accounts WHERE email = 'helper@dead-air.example'
                """
            )
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'specialist@dead-air.example'"
            ).fetchone()[0]

        person = self.login("person")
        helper = self.login("helper")
        other = self.login("other")
        specialist = self.login("specialist")

        browse = "/matching/requests"
        self.assertEqual(other.get(browse).status_code, 403)
        self.assertEqual(person.post(browse, data={"topic": "affordable"}).status_code, 400)
        self.assertEqual(self.post(person, browse, topic="affordable").status_code, 400)
        self.assertEqual(self.post(person, browse, topic="affordable", consent="yes", note="private").status_code, 400)
        self.assertNotIn("Участник #", specialist.get(browse).get_data(as_text=True))
        self.assertEqual(self.post(person, browse, topic="affordable", consent="yes").status_code, 303)
        self.assertEqual(self.post(person, browse, topic="booking", consent="yes").status_code, 409)

        directory = specialist.get(browse).get_data(as_text=True)
        offer_path = re.search(r'action="(/matching/requests/[^/]+/offers)"', directory)[1]
        for private_value in ("Скрито име на участника", "person@dead-air.example", "Личен демо профил"):
            self.assertNotIn(private_value, directory)
        self.assertEqual(self.post(other, offer_path).status_code, 403)
        self.assertEqual(self.post(helper, offer_path).status_code, 303)
        self.assertEqual(self.post(specialist, offer_path).status_code, 303)
        self.assertEqual(self.post(specialist, offer_path).status_code, 409)

        inbox = person.get("/matching").get_data(as_text=True)
        volunteer_path, specialist_path = re.findall(r'action="(/matching/offers/[^/]+/decision)"', inbox)
        slots_link = f"/slots?specialist={specialist_id}#available-heading"
        specialist_profile = f"/therapists/{specialist_id}"
        self.assertNotIn(slots_link, inbox)
        self.assertIn(f'href="{specialist_profile}"', inbox)
        self.assertEqual(self.post(other, specialist_path, decision="accept").status_code, 404)
        self.assertEqual(self.post(person, volunteer_path, decision="accept").status_code, 303)
        self.assertEqual(self.post(person, specialist_path, decision="decline").status_code, 303)
        self.assertEqual(self.post(person, specialist_path, decision="accept").status_code, 409)

        inbox = person.get("/matching").get_data(as_text=True)
        self.assertIn('href="/sessions"', inbox)
        self.assertIn("Отклонено", inbox)
        self.assertNotIn(slots_link, inbox)
        self.assertNotIn(specialist_profile, inbox)
        self.assertNotIn("Скрито име на участника", helper.get(browse).get_data(as_text=True))

        close_path = offer_path.removesuffix("offers") + "close"
        self.assertEqual(self.post(other, close_path).status_code, 404)
        self.assertEqual(self.post(person, close_path).status_code, 303)
        self.assertNotIn(offer_path, specialist.get(browse).get_data(as_text=True))
        self.assertEqual(self.post(specialist, offer_path).status_code, 404)
        self.assertIn('href="/sessions"', person.get("/matching").get_data(as_text=True))

        self.assertEqual(self.post(person, browse, topic="booking", consent="yes").status_code, 303)
        new_directory = specialist.get(browse).get_data(as_text=True)
        new_offer_path = re.search(r'action="(/matching/requests/[^/]+/offers)"', new_directory)[1]
        self.assertNotEqual(new_offer_path, offer_path)
        self.assertEqual(self.post(helper, new_offer_path).status_code, 303)
        self.assertEqual(self.post(specialist, new_offer_path).status_code, 303)
        inbox = person.get("/matching").get_data(as_text=True)
        volunteer_path, specialist_path = re.findall(r'action="(/matching/offers/[^/]+/decision)"', inbox)
        self.assertEqual(self.post(person, volunteer_path, decision="decline").status_code, 303)
        self.assertEqual(self.post(person, specialist_path, decision="accept").status_code, 303)
        inbox = person.get("/matching").get_data(as_text=True)
        self.assertIn(f'href="{slots_link}"', inbox)
        self.assertIn(f'href="{specialist_profile}"', inbox)
        self.assertNotIn("Отворете календара", inbox)
