import os
import secrets
from datetime import UTC
from typing import Literal
from urllib.parse import urlsplit

import psycopg
from flask import Flask, Response, abort, g, render_template, request
from pydantic import BaseModel
from werkzeug.exceptions import HTTPException, SecurityError
from werkzeug.middleware.proxy_fix import ProxyFix

from backend import admin, auth, checkout, community, db, funding, matching, scheduling, slots


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
LEAFLET_ASSETS = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/"
CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'none'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
    "form-action 'self'",
    f"script-src 'self' {LEAFLET_ASSETS}leaflet.js",
    f"style-src 'self' {LEAFLET_ASSETS}leaflet.css",
    "font-src 'self'",
    f"img-src 'self' data: {LEAFLET_ASSETS}images/ https://tile.openstreetmap.org",
))


def configure_app(application):
    public_origin = os.environ.get("MIND_CORE_PUBLIC_ORIGIN", "").strip()
    secret = os.environ.get("MIND_CORE_SECRET_KEY", "")
    trusted_hosts = LOCAL_HOSTS
    trust_proxy = os.environ.get("MIND_CORE_TRUST_PROXY") == "1"
    if public_origin:
        try:
            address = urlsplit(public_origin)
            hostname, port = address.hostname, address.port
        except ValueError:
            raise RuntimeError("Set MIND_CORE_PUBLIC_ORIGIN to an HTTPS origin.") from None
        if (
            address.scheme != "https" or not hostname or address.username is not None
            or address.path not in ("", "/") or address.query or address.fragment
            or any(character.isspace() for character in hostname)
        ):
            raise RuntimeError("Set MIND_CORE_PUBLIC_ORIGIN to an HTTPS origin.")
        if len(secret) < 32:
            raise RuntimeError("Set MIND_CORE_SECRET_KEY to a stable random secret for public use.")
        if os.environ.get("FLASK_DEBUG", "").lower() not in ("", "0", "false", "no"):
            raise RuntimeError("Disable Flask debug mode for public use.")
        host = f"[{hostname}]" if ":" in hostname else hostname
        authority = f"{host}:{port}" if port and port != 443 else host
        public_origin = f"https://{authority}"
        trusted_hosts = (host,)

    if trust_proxy and not public_origin:
        raise RuntimeError("Set MIND_CORE_PUBLIC_ORIGIN before enabling reverse proxy trust.")
    if secret and len(secret) < 32:
        raise RuntimeError("Use at least 32 characters for MIND_CORE_SECRET_KEY.")
    if trust_proxy:
        # A single reverse proxy must overwrite these headers and be the only upstream client.
        application.wsgi_app = ProxyFix(application.wsgi_app, x_for=1, x_proto=1)

    application.session_interface = auth.FormSessionInterface()
    application.config.update(
        PUBLIC_ORIGIN=public_origin,
        TRUSTED_HOSTS=trusted_hosts,
        SECRET_KEY=secret or secrets.token_bytes(32),
        SESSION_COOKIE_NAME="mind_core_form",
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=bool(public_origin),
        PERMANENT_SESSION_LIFETIME=auth.SESSION_DURATION,
        MAX_CONTENT_LENGTH=16 * 1024,
        MAX_FORM_MEMORY_SIZE=32 * 1024,
        MAX_FORM_PARTS=32,
    )


app = Flask(__name__)
configure_app(app)
app.register_blueprint(auth.routes)
app.register_blueprint(slots.routes)
app.register_blueprint(funding.routes)
app.register_blueprint(checkout.routes)
app.register_blueprint(admin.routes)
app.register_blueprint(community.routes)
app.register_blueprint(scheduling.routes)
app.register_blueprint(matching.routes)
app.register_blueprint(funding.public_routes)
app.add_template_global(auth.csrf_token)
app.add_template_filter(auth.specialist_display_name)


@app.template_global()
def current_account():
    return auth.current_account()


@app.template_filter()
def slot_time(value):
    return value.astimezone(UTC).strftime("%d.%m.%Y, %H:%M UTC")


@app.before_request
def protect_request():
    public_origin = app.config["PUBLIC_ORIGIN"]
    if public_origin and request.host_url.rstrip("/") != public_origin:
        abort(400, "Отворете сайта през неговия защитен HTTPS адрес.")
    if request.url_rule is None or request.method in ("GET", "HEAD", "OPTIONS"):
        return

    if request.endpoint == "community.chat":
        request.max_content_length = 32 * 1024

    source_origin = request.headers.get("Origin")
    referer = request.headers.get("Referer")
    if source_origin is None and referer:
        try:
            source = urlsplit(referer)
            source_origin = f"{source.scheme}://{source.netloc}"
        except ValueError:
            abort(400, "Отворете формуляра от този сайт и опитайте отново.")
    if (
        request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site")
        or (source_origin is not None and source_origin != request.host_url.rstrip("/"))
    ):
        abort(400, "Отворете формуляра от този сайт и опитайте отново.")

    auth.require_csrf()


@app.after_request
def protect_response(response):
    if response.mimetype == "text/html":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    if request.endpoint == "slots.dashboard":
        response.headers["Content-Security-Policy"] += "; connect-src 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if app.config["PUBLIC_ORIGIN"] and request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.get("/")
def home() -> str:
    return render_template("index.html", account=auth.current_account())


@app.get("/how-it-works")
def how_it_works() -> str:
    return render_template("how_it_works.html")


@app.get("/health")
def health() -> dict[str, str]:
    return HealthResponse().model_dump()


@app.errorhandler(HTTPException)
def http_error(error):
    if isinstance(error, SecurityError):
        return Response("Невалиден адрес на сайта.", status=400, mimetype="text/plain")

    default_messages = {
        404: "Страницата не е намерена.",
        405: "Това действие не е достъпно по този начин.",
        413: "Формулярът е твърде голям.",
    }
    message = error.description
    if message == type(error).description:
        message = default_messages.get(error.code, "Действието не може да бъде изпълнено.")
    response = error.get_response()
    response.set_data(render_template(
        "error.html", code=error.code, message=message, navigation_account=g.get("current_account"),
    ))
    return response


@app.errorhandler(psycopg.Error)
@app.errorhandler(db.DatabaseConfigurationError)
def database_unavailable(error):
    return (
        render_template(
            "error.html",
            code=503,
            navigation_account=g.get("current_account"),
            message="Връзката с базата данни е временно недостъпна. Опитайте отново.",
        ),
        503,
    )
