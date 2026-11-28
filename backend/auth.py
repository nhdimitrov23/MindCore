"""Registration, profiles, sign-in and revocable PostgreSQL sessions."""

import re
import secrets
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal, NamedTuple, Self

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from psycopg.rows import dict_row
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from backend import db

routes = Blueprint("auth", __name__)
COOKIE_NAME = "dead_air_session"
SESSION_DURATION = timedelta(hours=8)
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")
PROFILE_TEXT_PATTERN = r"^[^\x00-\x1f\x7f]*$"


class Account(NamedTuple):
    id: int
    display_name: str
    role: str
    status: str = "active"


class LoginFields(BaseModel):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            to_lower=True,
            max_length=254,
            pattern=r"^[^\x00-\x20\x7f\s@]+@[^\x00-\x20\x7f\s@]+\.[^\x00-\x20\x7f\s@]+$",
        ),
    ]
    password: str = Field(min_length=1)


class SignupFields(LoginFields):
    password: str = Field(min_length=8)
    age_confirmed: Literal["yes"]
    role: Literal["person", "specialist"] = "person"

    @field_validator("role", mode="before")
    @classmethod
    def legacy_participant_role(cls, value):
        # Before role selection, signup ignored this field and always created a participant.
        return "person" if value == "sponsor" else value


class ProfileFields(BaseModel):
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=PROFILE_TEXT_PATTERN)
    ]
    city: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=100, pattern=PROFILE_TEXT_PATTERN)
    ] = ""


def optional_coordinate(value):
    if isinstance(value, str):
        return value.strip().replace(",", ".") or None
    return value


class SpecialistProfileFields(ProfileFields):
    city: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=PROFILE_TEXT_PATTERN)
    ] = Field()
    office_address: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=240, pattern=PROFILE_TEXT_PATTERN)
    ] = ""
    qualification: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=PROFILE_TEXT_PATTERN)
    ]
    latitude: Annotated[Decimal | None, Field(ge=-90, le=90), BeforeValidator(optional_coordinate)] = None
    longitude: Annotated[Decimal | None, Field(ge=-180, le=180), BeforeValidator(optional_coordinate)] = None

    @model_validator(mode="after")
    def coordinate_pair(self) -> Self:
        if (self.latitude is None) != (self.longitude is None) or (
            self.latitude is not None and not self.office_address
        ):
            raise ValueError("Both coordinates require a public office address.")
        return self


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
            "SELECT id, password_hash FROM accounts WHERE email = %s AND status <> 'disabled'",
            (email,),
        ).fetchone()
        is_valid = db.verify_password(password, account[1] if account else db.DUMMY_PASSWORD_HASH)
        if account is None or not is_valid:
            return None
        active_account = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND status <> 'disabled' FOR SHARE",
            (account[0],),
        ).fetchone()
        if active_account is None:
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
            SELECT accounts.id, accounts.display_name, accounts.role, accounts.status
            FROM web_sessions
            JOIN accounts ON accounts.id = web_sessions.account_id
            WHERE web_sessions.token_digest = %s AND web_sessions.expires_at > now()
                AND accounts.status <> 'disabled'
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
    if account.status != "active":
        message = "Профилът ви няма достъп до това действие."
        if role == "specialist":
            message = "Можете да публикувате часове след одобрение на профила."
        abort(403, message)
    return account


def revoke_session(token):
    digest = session_digest(token)
    if digest is not None:
        with db.connect() as connection:
            connection.execute("DELETE FROM web_sessions WHERE token_digest = %s", (digest,))


def render_login(error=None, email="", status=200):
    return (
        render_template("login.html", error=error, email=email),
        status,
    )


def create_account(email, password, role):
    password_hash = db.hash_password(password)
    display_name, status = ("Специалист", "pending") if role == "specialist" else ("Участник", "active")
    with db.connect() as connection:
        account = connection.execute(
            """
            INSERT INTO accounts (email, display_name, role, password_hash, status)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (email, display_name, role, password_hash, status),
        ).fetchone()
    return account is not None


@routes.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return render_template("signup.html", role="person")

    require_csrf()
    form = request.form.to_dict()
    try:
        fields = SignupFields.model_validate(form)
    except ValidationError as error:
        messages = {
            "age_confirmed": "Сайтът е само за хора на 18 и повече години.",
            "email": "Въведете валиден имейл.",
            "password": "Паролата трябва да е поне 8 знака.",
            "role": "Изберете тип профил.",
        }
        failed = error.errors(include_url=False, include_context=False, include_input=False)
        invalid_fields = {failure["loc"][0] for failure in failed}
        first_message = next(message for field, message in messages.items() if field in invalid_fields)
        return render_template(
            "signup.html",
            error=first_message,
            email=form.get("email", "")[:254],
            age_confirmed=form.get("age_confirmed") == "yes",
            role=form.get("role"),
        ), 400

    if not create_account(fields.email, fields.password, fields.role):
        return render_template(
            "signup.html",
            error="Вече има профил с този имейл. Можете да влезете от страницата за вход.",
            email=fields.email,
            age_confirmed=True,
            role=fields.role,
        ), 409

    message = "Профилът е създаден. Влезте с имейла и паролата си."
    if fields.role == "specialist":
        message = "Профилът е създаден. Влезте, за да попълните данните за преглед."
    flash(message, "signup_success")
    return redirect(url_for("auth.login"), code=303)


def get_profile(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT city, office_address, latitude, longitude, qualification
            FROM account_profiles WHERE account_id = %s
            """,
            (account_id,),
        ).fetchone() or {}


def save_profile(account, fields):
    values = fields.model_dump()
    latitude, longitude = values.get("latitude"), values.get("longitude")
    with db.connect() as connection:
        updated = connection.execute(
            """
            UPDATE accounts SET display_name = %s
            WHERE id = %s AND role = %s AND status <> 'disabled'
            RETURNING id
            """,
            (fields.display_name, account.id, account.role),
        ).fetchone()
        if updated is None:
            abort(403, "Профилът ви няма достъп до това действие.")
        connection.execute(
            """
            INSERT INTO account_profiles (account_id, city, office_address, latitude, longitude, qualification)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (account_id) DO UPDATE SET
                city = EXCLUDED.city,
                office_address = EXCLUDED.office_address,
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude,
                qualification = EXCLUDED.qualification
            """,
            (
                account.id,
                fields.city,
                values.get("office_address", ""),
                round(latitude, 5) if latitude is not None else None,
                round(longitude, 5) if longitude is not None else None,
                values.get("qualification", ""),
            ),
        )


@routes.route("/account", methods=["GET", "POST"])
def account():
    current = current_account()
    if current is None:
        if request.method == "GET":
            return redirect(url_for("auth.login"), code=303)
        abort(401, "Влезте в профила си, за да продължите.")
    if current.role not in ("person", "specialist"):
        abort(403, "Профилът ви няма достъп до това действие.")
    if request.method == "GET":
        profile = get_profile(current.id)
        return render_template("account.html", account=current, values={
            **profile, "display_name": current.display_name,
        })

    require_csrf()
    values = request.form.to_dict()
    profile_fields = SpecialistProfileFields if current.role == "specialist" else ProfileFields
    try:
        fields = profile_fields.model_validate(values)
    except ValidationError as error:
        messages = {
            "display_name": "Въведете име до 100 знака.",
            "city": "Проверете името на града. Допустими са до 100 знака.",
            "office_address": "Проверете адреса на кабинета. Допустими са до 240 знака.",
            "qualification": "Въведете квалификация до 300 знака.",
            "latitude": "Въведете географска ширина между −90 и 90.",
            "longitude": "Въведете географска дължина между −180 и 180.",
            "coordinates": "За маркер на картата въведете публичен адрес и двете координати.",
        }
        invalid_fields = (
            issue["loc"][0] if issue["loc"] else "coordinates"
            for issue in error.errors(include_url=False, include_context=False, include_input=False)
        )
        errors = {field: messages[field] for field in invalid_fields}
        return render_template(
            "account.html", account=current, values=values, errors=errors
        ), 400

    save_profile(current, fields)
    flash("Промените са запазени.", "profile_success")
    return redirect(url_for("auth.account"), code=303)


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
    filter_keys = ("day", "kind", "specialist", "time", "other_than")
    filters = {key: request.args[key] for key in filter_keys if key in request.args}
    response = redirect(url_for("slots.dashboard", **filters), code=303)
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
