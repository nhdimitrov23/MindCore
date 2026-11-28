import unittest
from unittest.mock import patch

from backend.main import app

FRONTEND = "http://127.0.0.1:3000"


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(app.config, FRONTEND_ORIGIN=FRONTEND))
        self.client = app.test_client()

    def test_get_health_returns_json_and_allows_the_frontend(self):
        response = self.client.get("/health", headers={"Origin": FRONTEND})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], FRONTEND)
        self.assertIn("Origin", response.vary)

    def test_only_the_configured_origin_is_allowed(self):
        other_origin = "http://localhost:3000"
        with patch.dict(app.config, FRONTEND_ORIGIN=other_origin):
            denied = self.client.get("/health", headers={"Origin": FRONTEND})
            allowed = self.client.get("/health", headers={"Origin": other_origin})

        self.assertEqual(denied.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", denied.headers)
        self.assertEqual(allowed.headers["Access-Control-Allow-Origin"], other_origin)

    def test_configured_frontend_can_preflight_a_get(self):
        response = self.client.options(
            "/health",
            headers={
                "Origin": FRONTEND,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "content-type",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], FRONTEND)
        self.assertEqual(response.headers["Access-Control-Allow-Methods"], "GET")
        self.assertIn("Content-Type", response.headers["Access-Control-Allow-Headers"])


if __name__ == "__main__":
    unittest.main()
