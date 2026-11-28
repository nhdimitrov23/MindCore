import re
import secrets
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from backend import auth, db
from backend.main import app


def form_token(response):
    page = response.get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page)
    if token is None:
        raise AssertionError(f"CSRF token missing from response ({response.status_code})")
    return token.group(1)


def prepare_checkout(client, path, **selection):
    form = client.get(path)
    if form.status_code != 200:
        return form, None
    review = client.post(path, data={"csrf_token": form_token(form), **selection})
    if review.status_code != 200:
        return review, None
    quote = re.search(r'name="quote" value="([^"]+)"', review.get_data(as_text=True))
    if quote is None:
        raise AssertionError("Checkout review did not include a quote.")
    return review, {"csrf_token": form_token(review), "quote": quote[1], "outcome": "credited"}


class MilestoneTwoTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_sign_in_uses_password_and_sets_a_protected_cookie(self):
        token = form_token(self.client.get("/login"))
        session = secrets.token_urlsafe(32)
        password = secrets.token_urlsafe(18)
        with patch("backend.auth.open_session", return_value=session) as open_session:
            response = self.client.post(
                "/login", data={"csrf_token": token, "email": " PERSON@dead-air.example ", "password": password}
            )
        open_session.assert_called_once_with("person@dead-air.example", password, None)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/slots")
        cookie = next(value for value in response.headers.getlist("Set-Cookie") if value.startswith(auth.COOKIE_NAME))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_invalid_password_and_missing_csrf(self):
        data = {"email": "person@dead-air.example", "password": secrets.token_urlsafe(18)}
        with patch("backend.auth.open_session", return_value=None) as open_session:
            self.assertEqual(self.client.post("/login", data=data).status_code, 400)
            open_session.assert_not_called()
            data["csrf_token"] = form_token(self.client.get("/login"))
            response = self.client.post("/login", data=data)
        self.assertEqual(response.status_code, 401)
        self.assertIn("Невалиден имейл или парола.", response.get_data(as_text=True))

    def test_authenticated_post_forms_reject_missing_or_mismatched_csrf(self):
        csrf = form_token(self.client.get("/login"))
        mismatch = ("B" if csrf.startswith("A") else "A") + csrf[1:]
        forms = (
            ("/slots", "specialist", "backend.slots.create_slot"),
            ("/slots/1/reserve", "person", "backend.slots.reserve_slot"),
            ("/logout", "person", "backend.auth.revoke_session"),
        )
        for path, role, function in forms:
            with (
                patch("backend.auth.current_account", return_value=auth.Account(1, "Демо", role)),
                patch(function) as write,
            ):
                for data in ({}, {"csrf_token": mismatch}):
                    with self.subTest(path=path, includes_token=bool(data)):
                        response = self.client.post(path, data=data)
                        self.assertEqual(response.status_code, 400)
                        self.assertIn("Формулярът е изтекъл.", response.get_data(as_text=True))
                write.assert_not_called()

    def test_guest_and_wrong_roles_cannot_modify_slots(self):
        self.assertEqual(self.client.get("/slots").location, "/login")
        fields = {"csrf_token": form_token(self.client.get("/login"))}
        self.assertEqual(self.client.post("/slots", data=fields).status_code, 401)
        self.assertEqual(self.client.post("/slots/1/reserve", data=fields).status_code, 401)
        with (
            patch("backend.auth.current_account", return_value=auth.Account(1, "Демо спонсор", "sponsor")),
            patch("backend.slots.get_sponsor_totals", return_value=None),
        ):
            self.assertEqual(self.client.post("/slots", data=fields).status_code, 403)
            self.assertEqual(self.client.post("/slots/1/reserve", data=fields).status_code, 403)
            self.assertIn("Спонсорство", self.client.get("/slots").get_data(as_text=True))

    def test_specialist_form_rejects_invalid_times_and_conflicting_slots(self):
        future = datetime.now(UTC) + timedelta(days=1)
        start = future.strftime("%Y-%m-%dT%H:%M")
        end = (future + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        with (
            patch("backend.auth.current_account", return_value=auth.Account(2, "Демо специалист", "specialist")),
            patch("backend.slots.get_specialist_slots", return_value=[]),
            patch("backend.auth.get_profile", return_value={}),
            patch("backend.auth.latest_profile_review", return_value=None),
            patch("backend.slots.create_slot", side_effect=[1, None, 1, None]) as publish,
        ):
            token = form_token(self.client.get("/slots"))
            data = {"csrf_token": token, "starts_at": start, "ends_at": start}
            self.assertEqual(self.client.post("/slots", data=data).status_code, 400)
            publish.assert_not_called()
            data["ends_at"] = end
            self.assertEqual(self.client.post("/slots", data=data).status_code, 303)
            self.assertIn("Часът е публикуван.", self.client.get("/slots").get_data(as_text=True))
            rejected = self.client.post("/slots", data=data)
            self.assertEqual(rejected.status_code, 409)
            self.assertNotIn("Часът е публикуван.", rejected.get_data(as_text=True))
            self.assertNotIn("Часът е публикуван.", self.client.get("/slots").get_data(as_text=True))
            self.assertEqual(self.client.post("/slots", data=data).status_code, 303)
            failed_retry = self.client.post("/slots", data=data)
            self.assertEqual(failed_retry.status_code, 409)
            self.assertNotIn("Часът е публикуван.", failed_retry.get_data(as_text=True))
            self.assertNotIn("Часът е публикуван.", self.client.get("/slots").get_data(as_text=True))
        self.assertEqual(publish.call_args.args[0], 2)

    def test_reservation_only_uses_the_signed_in_person_and_rejects_a_repeat(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(3, "Демо участник", "person")),
            patch("backend.auth.get_profile", return_value={}),
            patch("backend.slots.get_person_slots", return_value=([], [], {})),
            patch("backend.slots.get_therapists", return_value=[]),
            patch("backend.slots.reserve_slot", side_effect=[4, None, 4, None]) as reserve,
        ):
            dashboard = self.client.get("/slots")
            self.assertIn("Няма свободни часове през този месец.", dashboard.get_data(as_text=True))
            token = form_token(dashboard)
            data = {"csrf_token": token, "person_id": "999"}
            self.assertEqual(self.client.post("/slots/1/reserve", data=data).status_code, 303)
            self.assertIn("Резервацията е потвърдена.", self.client.get("/slots").get_data(as_text=True))
            rejected = self.client.post("/slots/1/reserve", data=data)
            self.assertEqual(rejected.status_code, 409)
            self.assertNotIn("Резервацията е потвърдена.", rejected.get_data(as_text=True))
            self.assertNotIn("Резервацията е потвърдена.", self.client.get("/slots").get_data(as_text=True))
            self.assertEqual(self.client.post("/slots/1/reserve", data=data).status_code, 303)
            failed_retry = self.client.post("/slots/1/reserve", data=data)
            self.assertEqual(failed_retry.status_code, 409)
            self.assertNotIn("Резервацията е потвърдена.", failed_retry.get_data(as_text=True))
            self.assertNotIn("Резервацията е потвърдена.", self.client.get("/slots").get_data(as_text=True))
        self.assertEqual([call.args for call in reserve.call_args_list], [(3, 1)] * 4)
        self.assertTrue(all(call.kwargs == {"donated_only": True} for call in reserve.call_args_list))

    def test_participant_filters_reject_invalid_input_before_querying_slots(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(3, "Демо участник", "person")),
            patch("backend.slots.get_person_slots", return_value=([], [], {})) as slots,
        ):
            for query in ("day=2030-02-30", "day=0", "month=2030-13", "month=2030-2", "kind=unknown"):
                with self.subTest(query=query):
                    response = self.client.get(f"/slots?{query}")
                    self.assertEqual(response.status_code, 400)
            slots.assert_not_called()

    def test_password_verification_preserves_the_existing_scrypt_format(self):
        password = secrets.token_urlsafe(18)
        stored = db.hash_password(password)
        self.assertTrue(db.verify_password(password, stored))
        self.assertFalse(db.verify_password(password + "x", stored))
        self.assertFalse(db.verify_password(password, "bad hash"))

    def test_database_configuration_failure_is_a_safe_error(self):
        with patch("backend.auth.open_session", side_effect=db.DatabaseConfigurationError("private detail")):
            token = form_token(self.client.get("/login"))
            response = self.client.post(
                "/login", data={"csrf_token": token, "email": "person@dead-air.example", "password": "demo"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("базата данни", response.get_data(as_text=True))
        self.assertNotIn("private detail", response.get_data(as_text=True))
