import re
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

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
            "email": f"{local_part}@mind-core.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)
        return client

    def post(self, client, path, **fields):
        return client.post(path, data={"csrf_token": form_token(client.get("/login")), **fields})

    def seed_legacy_request(self, topic):
        with db.connect() as connection:
            connection.execute(
                """
                INSERT INTO matching_requests (id, owner_id, topic)
                SELECT %s, id, %s FROM accounts WHERE email = 'person@mind-core.example'
                """,
                (uuid4(), topic),
            )

    def seed_actors(self):
        with db.connect() as connection:
            for local_part in ("helper", "other"):
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, password_hash)
                    SELECT %s, 'Личен демо профил', role, password_hash
                    FROM accounts WHERE email = 'person@mind-core.example'
                    ON CONFLICT (email) DO NOTHING
                    """,
                    (f"{local_part}@mind-core.example",),
                )
            connection.execute(
                """
                UPDATE accounts SET display_name = 'Скрито име на участника'
                WHERE email = 'person@mind-core.example'
                """
            )
            connection.execute(
                """
                INSERT INTO volunteer_applications (account_id, full_name, expertise, background, availability, status)
                SELECT id, 'Демо Доброволец', 'Ориентиране в платформата', 'Демо опит', 'flexible', 'approved'
                FROM accounts WHERE email = 'helper@mind-core.example'
                ON CONFLICT (account_id) DO NOTHING
                """
            )
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'specialist@mind-core.example'"
            ).fetchone()[0]
        return specialist_id

    def test_existing_requests_and_offer_decisions_remain_private(self):
        specialist_id = self.seed_actors()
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
        self.seed_legacy_request("affordable")
        self.assertEqual(self.post(
            person, browse, topic="stress", description="Демо описание", consent="yes",
        ).status_code, 409)

        directory = specialist.get(browse).get_data(as_text=True)
        offer_path = re.search(r'action="(/matching/requests/[^/]+/offers)"', directory)[1]
        for private_value in ("Скрито име на участника", "person@mind-core.example", "Личен демо профил"):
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

        self.seed_legacy_request("booking")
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
        self.assertEqual(self.post(person, new_offer_path.removesuffix("offers") + "close").status_code, 303)

    def test_therapy_post_is_visible_only_to_approved_specialists(self):
        self.seed_actors()
        person, helper, specialist = (self.login(role) for role in ("person", "helper", "specialist"))
        browse = "/matching/requests"
        page = person.get("/matching").get_data(as_text=True)
        for topic in ("depression", "abuse", "addiction", "other"):
            self.assertIn(f'value="{topic}"', page)
        self.assertLess(page.index('id="matching-topic"'), page.index('id="matching-description"'))
        self.assertNotIn('value="booking"', page)
        self.assertEqual(self.post(person, browse, topic="other", description="", consent="yes").status_code, 400)
        self.assertEqual(self.post(person, browse, topic="anxiety", description="x" * 1001, consent="yes").status_code, 400)
        unpublished = self.post(person, browse, topic="other", description="Поверително демо описание.")
        self.assertEqual(unpublished.status_code, 400)
        description = "Поверително демо описание. <example>"
        posted = self.post(person, browse, topic="other", description=description, consent="yes")
        self.assertEqual(posted.status_code, 303)
        directory = specialist.get(browse).get_data(as_text=True)
        self.assertIn("Поверително демо описание. &lt;example&gt;", directory)
        self.assertNotIn("Скрито име на участника", directory)
        self.assertNotIn("person@mind-core.example", directory)
        self.assertNotIn("Поверително демо описание.", helper.get(browse).get_data(as_text=True))
        offer_path = re.search(r'action="(/matching/requests/[^/]+/offers)"', directory)[1]
        self.assertEqual(self.post(helper, offer_path).status_code, 404)
        self.assertEqual(self.post(specialist, offer_path).status_code, 303)
        self.assertIn("Поверително демо описание.", person.get("/matching").get_data(as_text=True))
        self.assertEqual(self.post(person, offer_path.removesuffix("offers") + "close").status_code, 303)
        self.assertNotIn("Поверително демо описание.", specialist.get(browse).get_data(as_text=True))
        post_id = offer_path.split("/")[-2]
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT description FROM matching_requests WHERE id = %s", (post_id,),
            ).fetchone(), (None,))
