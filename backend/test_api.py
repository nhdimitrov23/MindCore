import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from backend import auth
from backend.main import app


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_homepage_explains_dead_air_and_links_to_both_account_actions(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/html")
        page = response.get_data(as_text=True)
        self.assertIn('lang="bg"', page)
        self.assertIn("По-достъпна психологическа подкрепа", page)
        self.assertIn("BURZUM", page)
        self.assertNotIn("LiberHack", page)
        self.assertIn('id="about"', page)
        self.assertIn('id="support"', page)
        self.assertEqual(page.count("<section "), 3)
        self.assertIn('href="/signup"', page)
        self.assertIn('href="/login"', page)
        self.assertNotIn("демо", page.lower())

    def test_flask_serves_the_homepage_stylesheet(self):
        stylesheet = "/static/site.css"
        home = self.client.get("/")
        self.assertIn(stylesheet, home.get_data(as_text=True))
        with self.client.get(stylesheet) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "text/css")

    def test_home_links_to_bulgarian_help_page(self):
        home = self.client.get("/").get_data(as_text=True)
        navigation = home.partition("<nav ")[2].partition("</nav>")[0]
        self.assertIn('href="/how-it-works"', navigation)
        self.assertNotIn('href="#', navigation)
        response = self.client.get("/how-it-works")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Как работи Dead Air", page)
        self.assertIn("UTC", page)
        self.assertIn('href="/slots"', page)

    def test_public_session_comparison_links_to_standard_and_reduced_bookings(self):
        response = self.client.get("/sessions")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('href="/slots?kind=standard"', page)
        self.assertIn('href="/slots?kind=reduced"', page)

    def test_specialist_browsing_uses_the_saved_city_and_supports_an_override(self):
        def office(account_id, name, city, latitude=None, longitude=None):
            return {
                "id": account_id, "display_name": name, "city": city,
                "office_address": f"Демо кабинет {account_id}" if latitude is not None else "",
                "qualification": "", "latitude": latitude, "longitude": longitude,
            }

        offices = [
            office(1, "Алекс", "София"),
            office(2, "Борис", "Варна"),
            office(3, "Валери", "Бургас", 42.50, 27.45),
            office(4, "Дани", ""),
        ]
        with (
            patch("backend.auth.current_account", return_value=auth.Account(5, "Демо участник", "person")),
            patch("backend.auth.get_profile", return_value={"city": "  bUrGaS  "}),
            patch("backend.slots.get_therapists", return_value=offices),
        ):
            local = self.client.get("/therapists").get_data(as_text=True)
            self.assertRegex(local, r'id="browse-city"[^>]+value="Бургас"')
            self.assertRegex(local, r'id="therapist-map-center">\[42\.\d+, 27\.\d+\]')
            self.assertIn("Демо кабинет 3", local)
            self.assert_specialists_in_order(local, (3, 2, 1, 4))

            override = self.client.get("/therapists", query_string={"city": "Sofia"}).get_data(as_text=True)
            self.assert_specialists_in_order(override, (1, 3, 2, 4))
            self.assertRegex(override, r'id="therapist-map-center">\[42\.\d+, 23\.\d+\]')

            national = self.client.get("/therapists?city=").get_data(as_text=True)
            self.assert_specialists_in_order(national, (1, 2, 3, 4))
            self.assertIn('id="therapist-map-center">null</script>', national)

            unavailable = self.client.get("/therapists?city=demo-unknown-city").get_data(as_text=True)
            self.assertIn('id="unknown-city"', unavailable)
            self.assert_specialists_in_order(unavailable, (1, 2, 3, 4))

            openings = [
                {
                    "id": item["id"], "kind": "standard", "specialist_id": item["id"],
                    "specialist": item["display_name"], "can_reserve": True,
                    "starts_at": datetime(2032, 1, 1, 10, tzinfo=UTC),
                }
                for item in offices
            ]
            with patch("backend.slots.get_person_slots", return_value=(openings, [], {})):
                dashboard = self.client.get("/slots?day=2032-01-01").get_data(as_text=True)
            choices = dashboard.partition('id="filter-specialist"')[2].partition("</select>")[0]
            self.assertLess(choices.index('value="3"'), choices.index('value="1"'))
            self.assertLess(dashboard.index('id="appointment-specialist-3"'), dashboard.index('id="appointment-specialist-1"'))

    def assert_specialists_in_order(self, page, account_ids):
        indexes = [page.index(f'href="/slots?specialist={account_id}"') for account_id in account_ids]
        self.assertEqual(indexes, sorted(indexes))

    def test_health_returns_json(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
