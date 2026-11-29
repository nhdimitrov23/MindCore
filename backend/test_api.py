import re
import unittest
from unittest.mock import patch

from backend import auth
from backend.main import app
from backend.test_m2 import form_token


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_homepage_explains_mind_core_and_links_to_both_account_actions(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/html")
        page = response.get_data(as_text=True)
        self.assertIn('lang="bg"', page)
        self.assertIn("По-достъпна психологическа подкрепа", page)
        self.assertIn("<title>Mind Core</title>", page)
        self.assertIn('class="brand" href="/" aria-label="Mind Core">', page)
        self.assertIn("BURZUM", page)
        self.assertNotIn("LiberHack", page)
        self.assertIn('id="about"', page)
        self.assertIn('id="support"', page)
        self.assertEqual(page.count("<section "), 4)
        self.assertIn('href="/signup"', page)
        self.assertIn('href="/login"', page)
        self.assertNotIn("демо", page.lower())

    def test_shared_navigation_stays_consistent_and_profile_is_last(self):
        def navigation(url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            return re.search(r'<nav[^>]*data-site-navigation[^>]*>(.*?)</nav>', response.get_data(as_text=True), re.S)[1]

        for viewer in (None, auth.Account(5, "Демо участник", "person")):
            with self.subTest(viewer=viewer), patch("backend.auth.current_account", return_value=viewer):
                home_nav = navigation("/")
                links = re.findall(r'href="([^"]+)"', home_nav)
                for path in ("/how-it-works", "/sessions", "/donate"):
                    self.assertEqual(re.findall(r'href="([^"]+)"', navigation(path)), links)
                if viewer:
                    self.assertEqual(links[-1], "/account")
                    self.assertIn('action="/logout"', home_nav)
                else:
                    self.assertEqual(links[-2:], ["/login", "/signup"])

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
        self.assertIn("Как работи Mind Core", page)
        self.assertIn("UTC", page)
        self.assertIn('href="/slots"', page)

    def test_public_session_comparison_links_to_standard_and_reduced_bookings(self):
        response = self.client.get("/sessions")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('href="/slots?kind=standard"', page)
        self.assertIn('href="/slots?kind=reduced"', page)

    def test_financial_support_link_opens_options_without_booking(self):
        sessions = self.client.get("/sessions").get_data(as_text=True)
        self.assertIn('href="/checkout/courses#support"', sessions)
        response = self.client.get("/checkout/courses")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('id="support"', page)
        self.assertIn("Ваучер за първа среща", page)
        self.assertIn("Отстъпка за пакет", page)
        self.assertIn('href="/login?continue_to=support"', page)
        login_path = "/login?continue_to=support"
        with patch("backend.auth.open_session", return_value="fictional-session"):
            login = self.client.post(login_path, data={
                "csrf_token": form_token(self.client.get(login_path)),
                "email": "person@mind-core.example",
                "password": "fictional-password",
            })
        self.assertEqual((login.status_code, login.location), (303, "/checkout/courses#support"))

    def test_specialist_catalog_browses_profiles_without_rendering_the_map(self):
        specialist = {
            "id": 3, "display_name": "Валери", "city": "Бургас", "office_address": "Демо кабинет",
            "qualification": "Демо квалификация", "delivery": "in_person",
            "latitude": 42.50, "longitude": 27.45,
        }
        with patch("backend.slots.get_therapists", return_value=[specialist]):
            response = self.client.get("/therapists/catalog")
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertIn("Каталог на специалистите", page)
            self.assertIn("Демо квалификация", page)
            self.assertIn('href="/therapists/3"', page)
            self.assertIn('href="/slots?specialist=3"', page)
            self.assertNotIn('id="therapist-map"', page)
            self.assertIn('href="/therapists"', page)
            profile = self.client.get("/therapists/3").get_data(as_text=True)
            self.assertIn('href="/therapists/catalog"', profile)

    def test_burgas_map_has_no_city_selector_and_ignores_old_city_links(self):
        office = {
            "id": 3, "display_name": "Валери", "city": "Бургас", "office_address": "Демо кабинет",
            "qualification": "", "latitude": 42.50, "longitude": 27.45,
        }
        with patch("backend.slots.get_therapists", return_value=[office]):
            response = self.client.get("/therapists?city=Sofia")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertNotIn('name="city"', page)
        self.assertNotIn("София", page)
        self.assertRegex(page, r'id="therapist-map-center">\[42\.\d+, 27\.\d+\]')
        self.assertIn("Демо кабинет", page)
        self.assertIn('href="/slots?specialist=3"', page)

    def test_booking_filter_lists_names_without_repeating_the_city(self):
        with (
            patch("backend.auth.current_account", return_value=auth.Account(5, "Демо участник", "person")),
            patch("backend.slots.get_person_slots", return_value=([], [], {})),
            patch("backend.slots.get_therapists", return_value=[
                {"id": 2, "display_name": "Алекс Демо", "city": "Бургас"},
                {"id": 3, "display_name": "Специалист", "city": "Burgas"},
            ]),
        ):
            page = self.client.get("/slots").get_data(as_text=True)
        choices = page.partition('id="filter-specialist"')[2].partition("</select>")[0]
        self.assertIn('>Алекс Демо</option>', choices)
        self.assertIn('>Профил № 3</option>', choices)
        self.assertNotIn("Бургас", choices)
        self.assertNotIn("Burgas", choices)

    def test_health_returns_json(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
