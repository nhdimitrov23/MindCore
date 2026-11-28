"""Sign-in, form protection and revocable PostgreSQL sessions."""

import re
import secrets
from datetime import timedelta
from hashlib import sha256
from typing import Annotated, NamedTuple

from flask import Blueprint, abort, redirect, render_template, request, session, url_for
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from backend import db

routes = Blueprint("auth", __name__)
COOKIE_NAME = "dead_air_session"
SESSION_DURATION = timedelta(hours=8)
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")


class Account(NamedTuple):
    id: int
    display_name: str
    role: str


class LoginFields(BaseModel):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
        ),
    ]
    password: str = Field(min_length=1)


def csrf_token():
    token = session.get("csrf_token")
    if token is None:
        token = session["csrf_token"] = secrets.token_urlsafe(32)
    return token


def require_csrf():
    expected = session.get("csrf_token", "")
    posted = request.form.get("csrf_token", "")
    if not expected or not TOKEN_FORMAT.fullmatch(posted) or not secrets.compare_digest(expected, posted):
        abort(400, "Формулярът е изтекъл. Отворете страницата отново и опитайте пак.")


def session_digest(token):
    if token and TOKEN_FORMAT.fullmatch(token):
        return sha256(token.encode("ascii")).digest()
    return None


def open_session(email, password, previous_token):
    with db.connect() as connection:
        account = connection.execute(
            "SELECT id, password_hash FROM accounts WHERE email = %s", (email,)
        ).fetchone()
        is_valid = db.verify_password(password, account[1] if account else db.DUMMY_PASSWORD_HASH)
        if account is None or not is_valid:
            return None

        previous_digest = session_digest(previous_token)
        if previous_digest is not None:
            connection.execute("DELETE FROM web_sessions WHERE token_digest = %s", (previous_digest,))
        connection.execute("DELETE FROM web_sessions WHERE expires_at <= now()")
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO web_sessions (token_digest, account_id, expires_at) VALUES (%s, %s, now() + %s)",
            (session_digest(token), account[0], SESSION_DURATION),
        )
    return token


def current_account():
    digest = session_digest(request.cookies.get(COOKIE_NAME))
    if digest is None:
        return None
    with db.connect() as connection:
        row = connection.execute(
            """
            SELECT accounts.id, accounts.display_name, accounts.role
            FROM web_sessions
            JOIN accounts ON accounts.id = web_sessions.account_id
            WHERE web_sessions.token_digest = %s AND web_sessions.expires_at > now()
            """,
            (digest,),
        ).fetchone()
    return Account(*row) if row else None


def require_role(role):
    account = current_account()
    if account is None:
        abort(401, "Влезте в профила си, за да продължите.")
    if account.role != role:
        abort(403, "Профилът ви няма достъп до това действие.")
    return account


def revoke_session(token):
    digest = session_digest(token)
    if digest is not None:
        with db.connect() as connection:
            connection.execute("DELETE FROM web_sessions WHERE token_digest = %s", (digest,))


def render_login(error=None, email="", status=200):
    return (
        render_template("login.html", demo_accounts=db.DEMO_ACCOUNTS, error=error, email=email),
        status,
    )


@routes.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_login()

    require_csrf()
    try:
        fields = LoginFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_login("Въведете валиден имейл и парола.", status=400)
    token = open_session(fields.email, fields.password, request.cookies.get(COOKIE_NAME))
    if token is None:
        return render_login("Невалиден имейл или парола.", email=fields.email, status=401)

    session.clear()
    response = redirect(url_for("slots.dashboard"), code=303)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=True,
        samesite="Strict",
        secure=request.is_secure,
    )
    return response


@routes.post("/logout")
def logout():
    require_csrf()
    revoke_session(request.cookies.get(COOKIE_NAME))
    session.clear()
    response = redirect(url_for("auth.login"), code=303)
    response.delete_cookie(COOKIE_NAME, httponly=True, samesite="Strict", secure=request.is_secure)
    return response
