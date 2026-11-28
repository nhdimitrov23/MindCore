import os
import secrets
import unittest
from unittest.mock import patch

from flask import Flask
from werkzeug.datastructures import MultiDict
from werkzeug.routing import UUIDConverter

from backend.main import app
from backend.test_m2 import form_token


class RequestSecurityTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_every_post_route_rejects_missing_csrf_before_using_the_database(self):
        writes = [route for route in app.url_map.iter_rules() if "POST" in route.methods]
        self.assertGreater(len(writes), 10)
        adapter = app.url_map.bind("localhost")
        example_uuid = "a394312b-120a-4adc-9d55-14cff9c5b8ff"
        for route in writes:
            arguments = {
                parameter: example_uuid if isinstance(converter, UUIDConverter) else 1
                for parameter, converter in route._converters.items()
            }
            path = adapter.build(route.endpoint, arguments, method="POST")
            with self.subTest(path=path), patch("backend.db.connect") as connect:
                response = self.client.post(path)
                self.assertEqual(response.status_code, 400)
                self.assertIn("Формулярът е изтекъл.", response.get_data(as_text=True))
                connect.assert_not_called()

    def test_form_checks_origin_and_requires_exactly_one_token(self):
        token = form_token(self.client.get("/login"))
        fields = {"email": "fixture@dead-air.example", "password": "fixture-password", "csrf_token": token}
        with patch("backend.auth.open_session", return_value=None) as open_session:
            for headers in (
                {"Origin": "https://different.example"},
                {"Sec-Fetch-Site": "cross-site"},
                {"Referer": "https://different.example/form"},
            ):
                with self.subTest(headers=headers):
                    self.assertEqual(self.client.post("/login", data=fields, headers=headers).status_code, 400)
            duplicate = MultiDict([*fields.items(), ("csrf_token", token)])
            self.assertEqual(self.client.post("/login", data=duplicate).status_code, 400)
            open_session.assert_not_called()
            same_origin = self.client.post("/login", data=fields, headers={"Origin": "http://localhost"})
            self.assertEqual(same_origin.status_code, 401)
            open_session.assert_called_once()

    def test_pages_set_browser_protections_and_reject_unknown_hosts(self):
        response = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertIn("form-action 'self'", response.headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/", base_url="http://different.example").status_code, 400)

    def test_public_mode_enforces_https_and_secures_both_cookies(self):
        from backend.main import configure_app

        with (
            patch.dict(os.environ, DEAD_AIR_PUBLIC_ORIGIN="https://dead-air.example", DEAD_AIR_SECRET_KEY=""),
            self.assertRaises(RuntimeError),
        ):
            configure_app(Flask("fixture"))

        origin = "https://dead-air.example"
        config = {
            "PUBLIC_ORIGIN": origin,
            "SESSION_COOKIE_SECURE": True,
            "TRUSTED_HOSTS": ["dead-air.example"],
        }
        with patch.dict(app.config, config):
            self.assertEqual(self.client.get("/login", base_url="http://dead-air.example").status_code, 400)
            login = self.client.get("/login", base_url=origin)
            self.assertIn("max-age=31536000", login.headers["Strict-Transport-Security"])
            form_cookie = login.headers["Set-Cookie"]
            for attribute in ("Secure", "HttpOnly", "SameSite=Strict"):
                self.assertIn(attribute, form_cookie)
            fields = {
                "email": "fixture@dead-air.example",
                "password": "fixture-password",
                "csrf_token": form_token(login),
            }
            with patch("backend.auth.open_session", return_value=secrets.token_urlsafe(32)):
                response = self.client.post("/login", data=fields, base_url=origin)
            self.assertEqual(response.status_code, 303)
            auth_cookie = next(cookie for cookie in response.headers.getlist("Set-Cookie")
                               if cookie.startswith("dead_air_session="))
            for attribute in ("Secure", "HttpOnly", "SameSite=Strict"):
                self.assertIn(attribute, auth_cookie)
