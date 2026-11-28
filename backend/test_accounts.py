import secrets
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from backend import auth
from backend.main import app
from backend.test_m2 import form_token


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_specialist_signup_creates_a_pending_account(self):
        with patch("backend.auth.db.connect") as connect:
            connection = connect.return_value.__enter__.return_value
            connection.execute.return_value.fetchone.return_value = (1,)
            response = self.client.post("/signup", data={
                "csrf_token": form_token(self.client.get("/signup")),
                "email": "therapist@dead-air.example",
                "password": "fictional-demo-password",
                "adult_attestation": "yes",
                "display_name": "  Демо Специалист  ",
                "role": "specialist",
                "city": "София",
            })
        self.assertEqual((response.status_code, response.location), (303, "/login"))
        self.assertFalse(any(
            "INSERT INTO account_profiles" in call.args[0]
            for call in connection.execute.call_args_list
        ))
        parameters = connection.execute.call_args.args[1]
        self.assertEqual(parameters[::2], ("therapist@dead-air.example", "specialist", "pending"))
        self.assertEqual(parameters[1], "Демо Специалист")

    def test_signup_requires_the_attestation_for_the_selected_role(self):
        token = form_token(self.client.get("/signup"))
        fields = {"csrf_token": token, "display_name": "Демо Име", "email": "person@dead-air.example",
                  "password": "fictional-demo-password", "expertise": "Организация",
                  "background": "Демо опит", "availability": "weekdays"}
        with patch("backend.auth.db.connect") as connect:
            for role, wrong_attestation in (("person", "adult_attestation"), ("specialist", "age_confirmed"),
                                             ("volunteer", "age_confirmed")):
                with self.subTest(role=role):
                    response = self.client.post("/signup", data={**fields, "role": role, wrong_attestation: "yes"})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("Сайтът е само за хора на 18 и повече години.", response.get_data(as_text=True))
            connect.assert_not_called()

    def test_volunteer_signup_requires_expertise_and_stores_a_private_application(self):
        fields = {"csrf_token": form_token(self.client.get("/signup")), "role": "volunteer",
                  "display_name": "  Демо Доброволец  ", "email": "volunteer@dead-air.example",
                  "password": "fictional-demo-password", "adult_attestation": "yes",
                  "background": "  Демо опит  ", "availability": "weekends"}
        with patch("backend.auth.db.connect") as connect:
            invalid = self.client.post("/signup", data=fields)
            self.assertEqual(invalid.status_code, 400)
            self.assertIn("Демо опит", invalid.get_data(as_text=True))
            connect.assert_not_called()
            connection = connect.return_value.__enter__.return_value
            connection.execute.return_value.fetchone.return_value = (1,)
            registered = self.client.post("/signup", data={**fields, "expertise": "  Достъпност  "})
        self.assertEqual((registered.status_code, registered.location), (303, "/login"))
        self.assertEqual(connection.execute.call_args.args[1], (1, "Демо Доброволец", "Достъпност", "Демо опит", "weekends"))

    def test_pending_specialist_lands_on_hours_and_can_open_the_profile_tab(self):
        account = auth.Account(2, "Специалист", "specialist", "pending")
        with (
            patch("backend.auth.current_account", return_value=account),
            patch("backend.auth.get_profile", return_value={}),
            patch("backend.auth.latest_profile_review", return_value=None),
        ):
            hours = self.client.get("/slots")
            profile = self.client.get("/account")
        self.assertEqual((hours.status_code, profile.status_code), (200, 200))
        hours_page, profile_page = (response.get_data(as_text=True) for response in (hours, profile))
        self.assertIn('href="/slots" aria-current="page">Часове</a>', hours_page)
        self.assertIn('href="/account">Профил</a>', hours_page)
        self.assertIn("след одобрение", hours_page)
        self.assertNotIn('class="form-stack publish-form"', hours_page)
        self.assertNotIn('id="office-map"', hours_page)
        self.assertIn('href="/account" aria-current="page">Профил</a>', profile_page)
        self.assertIn('href="/slots">Часове</a>', profile_page)
        self.assertIn('id="office-map"', profile_page)

    def test_pending_specialist_cannot_publish(self):
        with patch("backend.auth.current_account", return_value=SimpleNamespace(
            id=2, display_name="Демо терапевт", role="specialist", status="pending"
        )):
            token = form_token(self.client.get("/login"))
            self.assertEqual(self.client.post("/slots", data={"csrf_token": token}).status_code, 403)

    def test_specialist_profile_passes_saved_pin_to_the_map_picker(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(2, "Демо терапевт", "specialist")),
            patch("backend.auth.get_profile", return_value={
                "city": "Демо град", "office_address": "Демо адрес", "qualification": "Демо квалификация",
                "latitude": Decimal("0.00000"), "longitude": Decimal("25.12345"),
            }),
            patch("backend.auth.latest_profile_review", return_value=None),
        ):
            response = self.client.get("/account")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertRegex(page, r'<input type="hidden" id="latitude" name="latitude"\s+value="0\.00000"')
        self.assertRegex(page, r'<input type="hidden" id="longitude" name="longitude"\s+value="25\.12345"')

    def test_specialist_profile_requires_a_coordinate_pair(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(2, "Демо терапевт", "specialist", "pending")),
            patch("backend.auth.get_profile", return_value={}),
            patch("backend.auth.latest_profile_review", return_value=None),
        ):
            response = self.client.post("/account", data={
                "csrf_token": form_token(self.client.get("/login")),
                "display_name": "Демо терапевт",
                "city": "Демо град",
                "office_address": "Демо адрес",
                "qualification": "Демо квалификация",
                "latitude": "0",
            })
        self.assertEqual(response.status_code, 400)

    def test_participant_profile_ignores_forged_role_and_specialist_fields(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(3, "Демо участник", "person")),
            patch("backend.auth.db.connect") as connect,
        ):
            connection = connect.return_value.__enter__.return_value
            connection.execute.return_value.fetchone.return_value = (3,)
            response = self.client.post("/account", data={
                "csrf_token": form_token(self.client.get("/login")),
                "display_name": "Демо име",
                "city": "Демо град",
                "account_id": "200",
                "role": "admin",
                "office_address": "Демо адрес",
            })
        self.assertEqual((response.status_code, response.location), (303, "/account"))
        lock, update, upsert = connection.execute.call_args_list
        self.assertEqual(lock.args[1], (3, "person"))
        self.assertEqual(update.args[1], ("Демо име", 3))
        self.assertEqual(upsert.args[1], (3, "Демо град", "", None, None, "", "in_person", ""))

    def test_login_preserves_slot_filters_on_the_local_dashboard(self):
        with patch("backend.auth.open_session", return_value=secrets.token_urlsafe(32)):
            url = "/login?day=2030-02-12&kind=sponsored&specialist=2"
            response = self.client.post(url, data={
                "csrf_token": form_token(self.client.get(url)),
                "email": "person@dead-air.example",
                "password": "fictional-demo-password",
            })
        self.assertEqual((response.status_code, response.location), (
            303, "/slots?day=2030-02-12&kind=sponsored&specialist=2",
        ))
