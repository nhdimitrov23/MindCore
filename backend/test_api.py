import unittest

from backend.main import app


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_homepage_renders_the_bulgarian_status_page(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/html")
        page = response.get_data(as_text=True)
        self.assertIn('lang="bg"', page)
        self.assertIn("<h1>Dead Air</h1>", page)
        self.assertIn("Приложението работи.", page)

    def test_flask_serves_the_homepage_stylesheet(self):
        stylesheet = "/static/site.css"
        home = self.client.get("/")
        self.assertIn(stylesheet, home.get_data(as_text=True))
        with self.client.get(stylesheet) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "text/css")

    def test_home_links_to_bulgarian_help_page(self):
        self.assertIn('href="/how-it-works"', self.client.get("/").get_data(as_text=True))
        response = self.client.get("/how-it-works")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Как работи демото", page)
        self.assertIn("UTC", page)
        self.assertIn('href="/slots"', page)

    def test_health_returns_json(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
