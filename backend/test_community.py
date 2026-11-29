from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend import auth, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class CommunityAccessTests(TestCase):
    def test_public_volunteer_page_prompts_sign_in(self):
        client = app.test_client()
        page = client.get("/volunteer")
        self.assertEqual(page.status_code, 200)
        self.assertIn('href="/login"', page.get_data(as_text=True))
        fields = {"csrf_token": form_token(client.get("/login"))}
        self.assertEqual(client.post("/volunteer", data=fields).status_code, 401)

    def test_chat_requires_a_supported_active_account(self):
        client = app.test_client()
        self.assertEqual(client.get("/chat").location, "/login")
        fields = {"csrf_token": form_token(client.get("/login"))}
        self.assertEqual(client.post("/chat/1", data=fields).status_code, 401)
        for role, status in (("sponsor", "active"), ("admin", "active"), ("specialist", "pending")):
            with self.subTest(role=role, status=status), patch.object(
                auth, "current_account", return_value=SimpleNamespace(id=1, role=role, status=status)
            ):
                self.assertEqual(client.get("/chat").status_code, 403)
                self.assertEqual(client.get("/chat/1").status_code, 403)
                self.assertEqual(client.post("/chat/1", data=fields).status_code, 403)


class CommunityDatabaseTests(DatabaseTestCase):
    def login(self, local_part):
        client = app.test_client()
        response = client.post("/login", data={
            "email": f"{local_part}@mind-core.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)
        return client

    def test_only_booking_members_can_list_read_and_send_escaped_messages(self):
        with db.connect() as connection:
            connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT 'other-person@mind-core.example', 'Друг демо участник', role, password_hash
                FROM accounts WHERE email = 'person@mind-core.example'
                """
            )
            slot_id = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                SELECT id, now() + interval '1 day', now() + interval '25 hours', 'standard'
                FROM accounts WHERE email = 'specialist@mind-core.example'
                RETURNING id
                """
            ).fetchone()[0]
            booking_id = connection.execute(
                """
                INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
                SELECT %s, id, 4000, 4000 FROM accounts WHERE email = 'person@mind-core.example'
                RETURNING id
                """,
                (slot_id,),
            ).fetchone()[0]

        path = f"/chat/{booking_id}"
        person = self.login("person")
        specialist = self.login("specialist")
        other = self.login("other-person")
        self.assertIn(f'href="{path}"', person.get("/chat").get_data(as_text=True))
        self.assertIn(f'href="{path}"', specialist.get("/chat").get_data(as_text=True))
        self.assertNotIn(f'href="{path}"', other.get("/chat").get_data(as_text=True))
        self.assertEqual(other.get(path).status_code, 404)
        attempt = {"csrf_token": form_token(other.get("/login")), "body": "Уточнение за часа."}
        self.assertEqual(other.post(path, data=attempt).status_code, 404)

        body = "<b>Удобен час.</b>"
        self.assertEqual(person.post(path, data={"body": body}).status_code, 400)
        fields = {"csrf_token": form_token(person.get(path))}
        for invalid_body in (" ", "x" * 2001, "a\x00b"):
            self.assertEqual(person.post(path, data={**fields, "body": invalid_body}).status_code, 400)
        sent = person.post(path, data={**fields, "body": body})
        self.assertEqual(sent.status_code, 303)
        shared = specialist.get(path).get_data(as_text=True)
        self.assertIn("&lt;b&gt;Удобен час.&lt;/b&gt;", shared)
        self.assertNotIn(body, shared)
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                """
                SELECT sender.email, message.body FROM booking_messages AS message
                JOIN accounts AS sender ON sender.id = message.sender_id
                WHERE message.booking_id = %s
                """,
                (booking_id,),
            ).fetchall(), [("person@mind-core.example", body)])

        self.assertIn('class="chat-message chat-message--incoming"', shared)
        self.assertIn("<time datetime=", shared)
        self.assertIn('class="chat-message chat-message--outgoing"', person.get(path).get_data(as_text=True))
        reply = "Предлагам да се видим онлайн."
        response = specialist.post(
            path, data={"csrf_token": form_token(specialist.get(path)), "body": reply}
        )
        self.assertEqual(response.status_code, 303)
        participant_page = person.get(path).get_data(as_text=True)
        self.assertIn(reply, participant_page)
        for direction in ("incoming", "outgoing"):
            self.assertEqual(participant_page.count(f'class="chat-message chat-message--{direction}"'), 1)

    def test_simultaneous_applications_preserve_one_application_and_its_review(self):
        first, second = self.login("person"), self.login("person")
        form_fields = {
            "full_name": "  Демо Кандидат  ",
            "expertise": "  Достъпност  ",
            "background": "  Демо опит  ",
            "availability": "evenings",
            "csrf_token": form_token(first.get("/volunteer")),
        }
        second_fields = {**form_fields, "csrf_token": form_token(second.get("/volunteer"))}
        self.assertEqual(first.post("/volunteer", data={**form_fields, "availability": "unknown"}).status_code, 400)
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [
                pool.submit(client.post, "/volunteer", data=fields)
                for client, fields in ((first, form_fields), (second, second_fields))
            ]
            self.assertEqual([attempt.result().status_code for attempt in attempts], [303, 303])
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT full_name, expertise, background, availability, status FROM volunteer_applications",
            ).fetchall(), [("Демо Кандидат", "Достъпност", "Демо опит", "evenings", "pending")])
            connection.execute("UPDATE volunteer_applications SET status = 'approved'")

        self.assertEqual(first.post("/volunteer", data={
            **form_fields, "expertise": "Друга демо дейност",
        }).status_code, 303)
        application = first.get("/volunteer").get_data(as_text=True)
        self.assertIn("Одобрена", application)
        self.assertIn("Демо Кандидат", application)
        self.assertIn("Демо опит", application)
        self.assertNotIn("Друга демо дейност", application)
        self.assertNotIn("Демо Кандидат", self.login("sponsor").get("/volunteer").get_data(as_text=True))
