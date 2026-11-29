import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend import db
from backend.main import app
from backend.test_database import DatabaseTestCase
from backend.test_m2 import form_token


class AuthLimitTests(DatabaseTestCase):
    @staticmethod
    def sign_in(email, source, password="fixture-password"):
        client = app.test_client()
        token = form_token(client.get("/login"))
        return client.post(
            "/login", data={"csrf_token": token, "email": email, "password": password},
            environ_overrides={"REMOTE_ADDR": source},
        )

    def test_concurrent_sign_in_respects_the_source_and_normalized_email_limit(self):
        variants = ["person@mind-core.example", " PERSON@mind-core.example "] * 6
        with patch("backend.auth.db.verify_password", return_value=False) as verify:
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(lambda email: self.sign_in(email, "192.0.2.10"), variants))
            self.assertCountEqual([reply.status_code for reply in replies], [401] * 8 + [429] * 4)
            self.assertTrue(all(reply.headers.get("Retry-After") for reply in replies if reply.status_code == 429))
            self.assertEqual(verify.call_count, 8)
            self.assertEqual(self.sign_in("person@mind-core.example", "192.0.2.11").status_code, 401)
            self.assertEqual(self.sign_in("specialist@mind-core.example", "192.0.2.10").status_code, 401)

    def test_signup_limit_expires_and_blocks_hashing_while_active(self):
        def sign_up(index):
            client = app.test_client()
            token = form_token(client.get("/signup"))
            return client.post(
                "/signup", data={
                    "csrf_token": token, "email": f"signup-{index}@mind-core.example",
                    "password": "fixture-password", "age_confirmed": "yes", "display_name": "Демо Участник",
                },
                environ_overrides={"REMOTE_ADDR": "192.0.2.12"},
            )

        with patch("backend.auth.db.hash_password", return_value=db.DUMMY_PASSWORD_HASH) as hash_password:
            self.assertEqual([sign_up(index).status_code for index in range(6)], [303] * 6)
            self.assertEqual(sign_up(6).status_code, 429)
            self.assertEqual(hash_password.call_count, 6)
            with db.connect() as connection:
                connection.execute("UPDATE auth_attempt_limits SET expires_at = now() - interval '1 minute'")
            self.assertEqual(sign_up(6).status_code, 303)
            with db.connect() as connection:
                self.assertFalse(connection.execute(
                    "SELECT EXISTS (SELECT 1 FROM auth_attempt_limits WHERE expires_at < now())"
                ).fetchone()[0])

    def test_successful_sign_ins_do_not_exhaust_the_email_limit(self):
        for _ in range(9):
            response = self.sign_in("person@mind-core.example", "192.0.2.13", self.demo_password)
            self.assertEqual(response.status_code, 303)


class AuthLimitErrorTests(unittest.TestCase):
    def test_signup_fails_before_hashing_when_rate_limit_storage_is_unavailable(self):
        client = app.test_client()
        token = form_token(client.get("/signup"))
        with (
            patch("backend.auth.db.connect", side_effect=db.DatabaseConfigurationError("fixture detail")),
            patch("backend.auth.db.hash_password", return_value=db.DUMMY_PASSWORD_HASH) as hash_password,
        ):
            response = client.post("/signup", data={
                "csrf_token": token, "email": "new@mind-core.example",
                "password": "fixture-password", "age_confirmed": "yes", "display_name": "Демо Участник",
            })
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("fixture detail", response.get_data(as_text=True))
        hash_password.assert_not_called()
