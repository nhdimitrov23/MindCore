from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend import auth, db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token, prepare_checkout


class SchedulingAccessTests(TestCase):
    def test_requests_require_a_supported_active_account(self):
        client = app.test_client()
        self.assertEqual(client.get("/schedule-requests").location, "/login")
        fields = {"csrf_token": form_token(client.get("/login"))}
        self.assertEqual(client.post("/schedule-requests/therapists/1", data=fields).status_code, 401)
        for role, status in (("sponsor", "active"), ("admin", "active"), ("specialist", "pending")):
            with self.subTest(role=role, status=status), patch.object(
                auth, "current_account", return_value=SimpleNamespace(id=1, role=role, status=status)
            ):
                self.assertEqual(client.get("/schedule-requests").status_code, 403)


class SchedulingDatabaseTests(DatabaseTestCase):
    def login(self, local_part):
        client = app.test_client()
        response = client.post("/login", data={
            "email": f"{local_part}@mind-core.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(response.status_code, 303)
        return client

    def test_offer_is_private_and_requires_ordinary_reservation(self):
        start = (datetime.now(UTC) + timedelta(days=2)).replace(second=0, microsecond=0)
        with db.connect() as connection:
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'specialist@mind-core.example'"
            ).fetchone()[0]
            other_specialist = connection.execute(
                """
                INSERT INTO accounts (email, display_name, role, password_hash)
                SELECT 'other-specialist@mind-core.example', 'Тест терапевт', role, password_hash
                FROM accounts WHERE id = %s RETURNING id
                """,
                (specialist_id,),
            ).fetchone()[0]
            slot_id = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                VALUES (%s, %s, %s, 'standard') RETURNING id
                """,
                (specialist_id, start, start + timedelta(hours=1)),
            ).fetchone()[0]

        person, specialist, other = self.login("person"), self.login("specialist"), self.login("other-specialist")
        path = f"/schedule-requests/therapists/{specialist_id}"
        requests = "/schedule-requests"
        preferred = (start - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        fields = {"preferred_at": preferred, "csrf_token": form_token(person.get(path))}
        self.assertEqual(person.post(path, data={"preferred_at": preferred}).status_code, 400)
        self.assertEqual(person.post(path, data={**fields, "preferred_at": "2000-01-01T10:00"}).status_code, 400)
        search = person.post(path, data={**fields, "action": "availability"})
        self.assertEqual(search.status_code, 303)
        self.assertIn(f"day={preferred[:10]}&time=", search.location)
        self.assertEqual(person.post(path, data=fields).status_code, 303)
        self.assertEqual(person.post(path, data=fields).status_code, 303)
        self.assertEqual(person.post(path, data={
            **fields, "preferred_at": start.strftime("%Y-%m-%dT%H:%M"),
        }).status_code, 409)

        with db.connect() as connection:
            [(request_id,)] = connection.execute("SELECT id FROM schedule_requests").fetchall()
            foreign_slot = connection.execute(
                """
                INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                VALUES (%s, %s, %s, 'standard') RETURNING id
                """,
                (other_specialist, start, start + timedelta(hours=1)),
            ).fetchone()[0]

        response_path = f"{requests}/{request_id}/respond"
        self.assertNotIn(response_path, other.get(requests).get_data(as_text=True))
        self.assertEqual(other.post(response_path, data={
            "csrf_token": form_token(other.get("/slots")), "decision": "decline",
        }).status_code, 404)
        response = {"csrf_token": form_token(specialist.get(requests)), "decision": "offer"}
        self.assertEqual(specialist.post(response_path, data={**response, "slot_id": foreign_slot}).status_code, 409)
        self.assertEqual(specialist.post(response_path, data={**response, "slot_id": slot_id}).status_code, 303)
        with db.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM bookings").fetchone()[0], 0)

        offer = person.get(requests).get_data(as_text=True)
        self.assertIn("Към резервацията", offer)
        checkout_path = f"/checkout/slots/{slot_id}"
        self.assertIn(checkout_path, offer)
        _, checkout_fields = prepare_checkout(person, checkout_path)
        reservation = person.post("/checkout/confirm", data=checkout_fields)
        self.assertEqual(reservation.status_code, 303)
        self.assertIn("Резервиран", person.get(requests).get_data(as_text=True))

        with db.connect() as connection:
            expired_id = connection.execute(
                """
                INSERT INTO schedule_requests (person_id, specialist_id, preferred_at, created_at)
                SELECT person_id, specialist_id, now() - interval '1 day', now() - interval '2 days'
                FROM schedule_requests WHERE id = %s RETURNING id
                """,
                (request_id,),
            ).fetchone()[0]
        self.assertEqual(person.post(path, data=fields).status_code, 303)
        with db.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT status FROM schedule_requests WHERE id = %s", (expired_id,),
            ).fetchone(), ("expired",))
            pending_id = connection.execute(
                "SELECT id FROM schedule_requests WHERE status = 'pending'",
            ).fetchone()[0]
        self.assertEqual(specialist.post(f"{requests}/{pending_id}/respond", data={
            **response, "decision": "decline",
        }).status_code, 303)
        self.assertIn("Отклонена", person.get(requests).get_data(as_text=True))
