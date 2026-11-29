from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

from backend import db, slots
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class AccessHardeningTests(DatabaseTestCase):
    def test_reservations_cannot_overlap_for_the_same_participant(self):
        start = datetime.now(UTC) + timedelta(days=10)
        end = start + timedelta(hours=1)
        with db.connect() as connection:
            person_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'person@mind-core.example'"
            ).fetchone()[0]
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'specialist@mind-core.example'"
            ).fetchone()[0]
            (other_person, other_specialist) = (
                connection.execute(
                    """
                    INSERT INTO accounts (email, display_name, role, password_hash)
                    SELECT %s, display_name, role, password_hash FROM accounts WHERE id = %s
                    RETURNING id
                    """,
                    (email, account_id),
                ).fetchone()[0]
                for email, account_id in (
                    ("overlap-person@mind-core.example", person_id),
                    ("overlap-specialist@mind-core.example", specialist_id),
                )
            )
            first, second, adjacent = (
                connection.execute(
                    """
                    INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
                    VALUES (%s, %s, %s, 'standard') RETURNING id
                    """,
                    fields,
                ).fetchone()[0]
                for fields in (
                    (specialist_id, start, end),
                    (other_specialist, start, end),
                    (specialist_id, end, end + timedelta(hours=1)),
                )
            )

        race = Barrier(2)

        def reserve_for(account_id, slot_id):
            with db.connect() as connection:
                return slots.reserve_in_transaction(connection, account_id, slot_id, slots.BOOKING_TYPES.__getitem__)

        def reserve(slot_id):
            race.wait(timeout=5)
            return reserve_for(person_id, slot_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, (first, second), timeout=10))
        self.assertEqual(sum(booking is not None for booking in results), 1)
        self.assertIsNotNone(reserve_for(person_id, adjacent))
        still_available = first if results[0] is None else second
        self.assertIsNotNone(reserve_for(other_person, still_available))

    def test_pending_schedule_conflict_explains_the_existing_request(self):
        with db.connect() as connection:
            specialist_id = connection.execute(
                "SELECT id FROM accounts WHERE email = 'specialist@mind-core.example'"
            ).fetchone()[0]
        client = app.test_client()
        login = client.post("/login", data={
            "email": "person@mind-core.example",
            "password": self.demo_password,
            "csrf_token": form_token(client.get("/login")),
        })
        self.assertEqual(login.status_code, 303)

        path = f"/schedule-requests/therapists/{specialist_id}"
        token = form_token(client.get(path))
        preferred_at = datetime.now(UTC) + timedelta(days=11)
        first = client.post(path, data={
            "csrf_token": token, "preferred_at": preferred_at.strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertEqual(first.status_code, 303)
        second = client.post(path, data={
            "csrf_token": token,
            "preferred_at": (preferred_at + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertEqual(second.status_code, 409)
        self.assertIn("която очаква отговор", second.get_data(as_text=True))
