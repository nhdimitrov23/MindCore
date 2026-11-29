"""Registration, profiles, sign-in and revocable PostgreSQL sessions."""

import re
import secrets
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import Annotated, Literal, NamedTuple, Self

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.sessions import SecureCookieSessionInterface
from itsdangerous import BadSignature
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from werkzeug.exceptions import TooManyRequests

from backend import course_refunds, course_support, db, localities

routes = Blueprint("auth", __name__)
COOKIE_NAME = "mind_core_session"
DONATION_BROWSER_KEY = "public_donation_browser"
LEGACY_DONATION_IDS_KEY = "donation_checkout_ids"
DONATION_SESSION_KEYS = (DONATION_BROWSER_KEY, LEGACY_DONATION_IDS_KEY)
SESSION_DURATION = timedelta(hours=8)
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")
PROFILE_TEXT_PATTERN = r"^[^\x00-\x1f\x7f]*$"
DELIVERY_LABELS = {"in_person": "Присъствено", "online": "Онлайн", "both": "Присъствено и онлайн"}
CityName = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=100, pattern=PROFILE_TEXT_PATTERN)
]
DisplayName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=PROFILE_TEXT_PATTERN)
]
SPECIALIST_ROLE_LABELS = {"специалист", "терапевт", "specialist", "therapist", "terapevt"}


class FormSessionInterface(SecureCookieSessionInterface):
    def open_session(self, app, request):
        form_session = super().open_session(app, request)
        if form_session is None or self.get_cookie_name(app) in request.cookies:
            return form_session

        previous_cookie = request.cookies.get("dead_air_form")
        if not previous_cookie:
            return form_session
        try:
            previous_session = self.get_signing_serializer(app).loads(
                previous_cookie, max_age=int(app.permanent_session_lifetime.total_seconds())
            )
        except BadSignature:
            return form_session

        # Preserve browser ownership of simulated donations and issue fresh form tokens.
        for key in DONATION_SESSION_KEYS:
            if key in previous_session:
                form_session[key] = previous_session[key]
        return form_session


def lacks_specialist_name(value):
    return not value.strip() or value.strip().casefold() in SPECIALIST_ROLE_LABELS


def specialist_display_name(value, account_id):
    return f"Профил № {account_id}" if lacks_specialist_name(value) else value


VOLUNTEER_AVAILABILITY = {
    "weekdays": "Делнични дни",
    "evenings": "Вечери",
    "weekends": "Почивни дни",
    "flexible": "Гъвкаво",
}
VOLUNTEER_ERRORS = {
    "full_name": "Въведете име и фамилия до 100 знака.",
    "expertise": "Въведете област на експертиза до 120 знака.",
    "background": "Опишете накратко опита си до 300 знака.",
    "availability": "Изберете кога обикновено сте на разположение.",
}
AUTH_LIMITS = {
    "login": (30, 8, timedelta(minutes=5)),
    "signup": (6, 3, timedelta(minutes=15)),
    "settings": (30, 8, timedelta(minutes=5)),
    "contact": (15, 3, timedelta(hours=1)),
    "donation": (10, 10, timedelta(minutes=15)),
}


class Account(NamedTuple):
    id: int
    display_name: str
    role: str
    status: str = "active"


EmailAddress = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^\x00-\x20\x7f\s@]+@[^\x00-\x20\x7f\s@]+\.[^\x00-\x20\x7f\s@]+$",
    ),
]


class LoginFields(BaseModel):
    email: EmailAddress
    password: str = Field(min_length=1)


class SignupFields(LoginFields):
    password: str = Field(min_length=8)
    display_name: DisplayName
    age_confirmed: Literal["yes"]
    role: Literal["person", "specialist", "volunteer"] = "person"

    @field_validator("role", mode="before")
    @classmethod
    def legacy_participant_role(cls, value):
        # Before role selection, signup ignored this field and always created a participant.
        return "person" if value == "sponsor" else value

    @model_validator(mode="after")
    def require_specialist_name(self):
        if self.role == "specialist" and lacks_specialist_name(self.display_name):
            raise ValueError("Enter a name for the specialist profile.")
        return self


class VolunteerFields(BaseModel):
    full_name: DisplayName
    expertise: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120, pattern=PROFILE_TEXT_PATTERN)
    ]
    background: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300, pattern=PROFILE_TEXT_PATTERN)
    ]
    availability: Literal["weekdays", "evenings", "weekends", "flexible"]


def volunteer_form_values(form):
    return {key: form.get(key, "")[:limit] for key, limit in (
        ("full_name", 100), ("expertise", 120), ("background", 300), ("availability", 16),
    )}


class SettingsFields(BaseModel):
    current_password: str = Field(min_length=1)


class EmailSettings(SettingsFields):
    email: EmailAddress


class PasswordSettings(SettingsFields):
    new_password: str = Field(min_length=8)
    confirm_password: str

    @field_validator("confirm_password")
    @classmethod
    def passwords_match(cls, value, info):
        if value != info.data.get("new_password"):
            raise ValueError("The new passwords must match.")
        return value


class ClosureSettings(SettingsFields):
    confirmed: Literal["yes"]


class ProfileFields(BaseModel):
    display_name: DisplayName
    city: Literal["Бургас"] = localities.BURGAS

    @field_validator("city", mode="before")
    @classmethod
    def fixed_city(cls, value):
        if not value or (isinstance(value, str) and localities.name_key(value) in localities.BURGAS_ALIASES):
            return localities.BURGAS
        return value


def optional_coordinate(value):
    if isinstance(value, str):
        return value.strip().replace(",", ".") or None
    return value


class SpecialistProfileFields(ProfileFields):
    office_address: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=240, pattern=PROFILE_TEXT_PATTERN)
    ] = ""
    office_directions: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=240, pattern=PROFILE_TEXT_PATTERN)
    ] = ""
    delivery: Literal["in_person", "online", "both"] = "in_person"
    qualification: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=PROFILE_TEXT_PATTERN)
    ]
    latitude: Annotated[Decimal | None, Field(ge=-90, le=90), BeforeValidator(optional_coordinate)] = None
    longitude: Annotated[Decimal | None, Field(ge=-180, le=180), BeforeValidator(optional_coordinate)] = None

    @field_validator("display_name")
    @classmethod
    def require_specialist_name(cls, value):
        if lacks_specialist_name(value):
            raise ValueError("Enter a name for the specialist profile.")
        return value

    @model_validator(mode="before")
    @classmethod
    def clear_online_office(cls, values):
        if isinstance(values, dict) and values.get("delivery") == "online":
            return {**values, "office_address": "", "office_directions": "", "latitude": None, "longitude": None}
        return values

    @model_validator(mode="after")
    def coordinate_pair(self) -> Self:
        if (self.latitude is None) != (self.longitude is None) or (
            (self.latitude is not None or self.office_directions) and not self.office_address
        ):
            raise ValueError("Directions and a map marker require a public office address.")
        return self


def csrf_token():
    token = session.get("csrf_token")
    if token is None:
        token = session["csrf_token"] = secrets.token_urlsafe(32)
    return token


def require_csrf():
    expected = session.get("csrf_token", "")
    tokens = request.form.getlist("csrf_token")
    posted = tokens[0] if len(tokens) == 1 else ""
    if not expected or not TOKEN_FORMAT.fullmatch(posted) or not secrets.compare_digest(expected, posted):
        abort(400, "Формулярът е изтекъл. Отворете страницата отново и опитайте пак.")


def session_digest(token):
    if token and TOKEN_FORMAT.fullmatch(token):
        return sha256(token.encode("ascii")).digest()
    return None


def enforce_auth_limit(action, email):
    """Reserve an attempt before hashing and return the source-and-email bucket."""
    source = "unknown"
    try:
        address = ip_address(request.remote_addr)
    except ValueError:
        pass
    else:
        if isinstance(address, IPv6Address):
            address = address.ipv4_mapped or IPv6Network((address, 64), strict=False).network_address
        source = str(address)

    source_limit, email_limit, window = AUTH_LIMITS[action]
    with db.connect() as connection:
        # Apply the source limit first so a limited source cannot create more email buckets.
        for principal, limit in (("", source_limit), (email, email_limit)):
            bucket = sha256(f"{action}\0{source}\0{principal}".encode()).digest()
            counted = connection.execute(
                """
                INSERT INTO auth_attempt_limits (bucket, attempts, expires_at)
                VALUES (%s, 1, statement_timestamp() + %s)
                ON CONFLICT (bucket) DO UPDATE SET
                    attempts = CASE
                        WHEN auth_attempt_limits.expires_at <= statement_timestamp() THEN 1
                        ELSE auth_attempt_limits.attempts + 1
                    END,
                    expires_at = CASE
                        WHEN auth_attempt_limits.expires_at <= statement_timestamp() THEN EXCLUDED.expires_at
                        ELSE auth_attempt_limits.expires_at
                    END
                WHERE auth_attempt_limits.expires_at <= statement_timestamp()
                    OR auth_attempt_limits.attempts < %s
                RETURNING attempts
                """,
                (bucket, window, limit),
            ).fetchone()
            if counted is None:
                break
        else:
            connection.execute(
                """
                WITH expired AS (
                    SELECT bucket FROM auth_attempt_limits WHERE expires_at <= statement_timestamp()
                    ORDER BY expires_at LIMIT 100 FOR UPDATE SKIP LOCKED
                )
                DELETE FROM auth_attempt_limits AS limits USING expired WHERE limits.bucket = expired.bucket
                """
            )
            return bucket

    raise TooManyRequests(
        description="Твърде много опити. Изчакайте малко и опитайте отново.",
        retry_after=int(window.total_seconds()),
    )


def open_session(email, password, previous_token):
    email_bucket = enforce_auth_limit("login", email)
    with db.connect() as connection:
        account = connection.execute(
            "SELECT id, password_hash FROM accounts WHERE email = %s AND status <> 'disabled'",
            (email,),
        ).fetchone()
        is_valid = db.verify_password(password, account[1] if account else db.DUMMY_PASSWORD_HASH)
        if account is None or not is_valid:
            return None
        active_account = connection.execute(
            """
            SELECT id FROM accounts
            WHERE id = %s AND email = %s AND password_hash = %s AND status <> 'disabled'
            FOR SHARE
            """,
            (account[0], email, account[1]),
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
        connection.execute("DELETE FROM auth_attempt_limits WHERE bucket = %s", (email_bucket,))
    return token


def current_account():
    if "current_account" in g:
        return g.current_account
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
    g.current_account = Account(*row) if row else None
    return g.current_account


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


def insert_volunteer_application(connection, account_id, fields):
    connection.execute(
        """
        INSERT INTO volunteer_applications (account_id, full_name, expertise, background, availability)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (account_id) DO NOTHING
        """,
        (account_id, fields.full_name, fields.expertise, fields.background, fields.availability),
    )


def create_account(email, password, display_name, role, volunteer=None):
    enforce_auth_limit("signup", email)
    password_hash = db.hash_password(password)
    status = "pending" if role == "specialist" else "active"
    with db.connect() as connection:
        created = connection.execute(
            """
            INSERT INTO accounts (email, display_name, role, password_hash, status)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (email, display_name, role, password_hash, status),
        ).fetchone()
        if created is not None and role == "person":
            connection.execute(
                "INSERT INTO account_profiles (account_id, city) VALUES (%s, %s)",
                (created[0], localities.BURGAS),
            )
        if created is not None and volunteer is not None:
            insert_volunteer_application(connection, created[0], volunteer)


@routes.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return render_template(
            "signup.html",
            role=request.args.get("role", "person"),
            availability_labels=VOLUNTEER_AVAILABILITY,
            volunteer_values={},
        )

    form = request.form.to_dict()
    selected_role = form.get("role")
    confirmation_key = "adult_attestation" if selected_role in ("specialist", "volunteer") else "age_confirmed"
    confirmations = request.form.getlist(confirmation_key)
    confirmation = confirmations[0] if len(confirmations) == 1 else ""
    try:
        fields = SignupFields.model_validate({**form, "age_confirmed": confirmation})
        volunteer = None
        if fields.role == "volunteer":
            volunteer = VolunteerFields.model_validate({**form, "full_name": fields.display_name})
    except ValidationError as error:
        messages = {
            "age_confirmed": "Сайтът е само за хора на 18 и повече години.",
            "display_name": "Въведете името, което искате да се показва в профила ви.",
            "email": "Въведете валиден имейл.",
            "password": "Паролата трябва да е поне 8 знака.",
            "role": "Изберете тип профил.",
            **VOLUNTEER_ERRORS,
        }
        failed = error.errors(include_url=False, include_context=False, include_input=False)
        invalid_fields = {failure["loc"][0] if failure["loc"] else "display_name" for failure in failed}
        first_message = next(message for field, message in messages.items() if field in invalid_fields)
        return render_template(
            "signup.html",
            error=first_message,
            email=form.get("email", "")[:254],
            age_confirmed=form.get("age_confirmed") == "yes",
            role=selected_role,
            display_name=form.get("display_name", "")[:100],
            volunteer_values=volunteer_form_values(form),
            availability_labels=VOLUNTEER_AVAILABILITY,
        ), 400

    role = "person" if volunteer else fields.role
    create_account(fields.email, fields.password, fields.display_name, role, volunteer)
    flash(
        "За нов профил използвайте паролата от регистрацията. "
        "Ако вече имате профил, използвайте досегашната си парола.",
        "signup_success",
    )
    return redirect(url_for("auth.login"), code=303)


def get_profile(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT a.email, p.city, p.office_address, p.latitude, p.longitude, p.qualification,
                   p.delivery, p.office_directions, v.status AS volunteer_status,
                   COALESCE((
                       SELECT sum(credits.unused_visits) FROM unused_course_orders AS credits
                       WHERE a.id = CASE WHEN a.role = 'specialist' THEN credits.specialist_id ELSE credits.person_id END
                   ), 0) AS unused_visits
            FROM accounts AS a LEFT JOIN account_profiles AS p ON p.account_id = a.id
            LEFT JOIN volunteer_applications AS v ON v.account_id = a.id AND a.role = 'person'
            WHERE a.id = %s
            """,
            (account_id,),
        ).fetchone() or {}


def latest_profile_review(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT status, details FROM specialist_profile_reviews WHERE account_id = %s
            ORDER BY id DESC LIMIT 1
            """,
            (account_id,),
        ).fetchone()


def apply_public_profile(connection, account_id, fields):
    values = fields.model_dump()
    latitude, longitude = values.get("latitude"), values.get("longitude")
    connection.execute("UPDATE accounts SET display_name = %s WHERE id = %s", (fields.display_name, account_id))
    connection.execute(
        """
        INSERT INTO account_profiles (
            account_id, city, office_address, latitude, longitude, qualification, delivery, office_directions
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (account_id) DO UPDATE SET
            city = EXCLUDED.city, office_address = EXCLUDED.office_address,
            latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude,
            qualification = EXCLUDED.qualification, delivery = EXCLUDED.delivery,
            office_directions = EXCLUDED.office_directions
        """,
        (
            account_id, fields.city, values.get("office_address", ""),
            round(latitude, 5) if latitude is not None else None,
            round(longitude, 5) if longitude is not None else None,
            values.get("qualification", ""), values.get("delivery", "in_person"), values.get("office_directions", ""),
        ),
    )


def save_profile(account, fields):
    with db.connect() as connection:
        owner = connection.execute(
            """
            SELECT id FROM accounts WHERE id = %s AND role = %s AND status <> 'disabled' FOR NO KEY UPDATE
            """,
            (account.id, account.role),
        ).fetchone()
        if owner is None:
            abort(403, "Профилът ви няма достъп до това действие.")
        if account.role == "specialist":
            connection.execute(
                """
                UPDATE specialist_profile_reviews SET status = 'superseded'
                WHERE account_id = %s AND status = 'pending'
                """,
                (account.id,),
            )
            connection.execute(
                "INSERT INTO specialist_profile_reviews (account_id, details) VALUES (%s, %s)",
                (account.id, Jsonb(fields.model_dump(mode="json"))),
            )
        else:
            apply_public_profile(connection, account.id, fields)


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
        return render_account(current, profile=profile)

    values = request.form.to_dict()
    profile_fields = SpecialistProfileFields if current.role == "specialist" else ProfileFields
    if current.role == "person":
        values.pop("city", None)
    try:
        fields = profile_fields.model_validate(values)
    except ValidationError as error:
        messages = {
            "display_name": "Въведете името, което искате да се показва в профила ви.",
            "city": "Присъствени срещи се предлагат само в Бургас.",
            "office_address": "Проверете адреса на кабинета. Допустими са до 240 знака.",
            "office_directions": "Въведете указания до 240 знака.",
            "delivery": "Изберете формат на срещите.",
            "qualification": "Въведете квалификация до 300 знака.",
            "latitude": "Въведете географска ширина между −90 и 90.",
            "longitude": "Въведете географска дължина между −180 и 180.",
            "coordinates": "За указания или маркер въведете публичен адрес. За маркер са нужни и двете координати.",
        }
        invalid_fields = (
            issue["loc"][0] if issue["loc"] else "coordinates"
            for issue in error.errors(include_url=False, include_context=False, include_input=False)
        )
        errors = {field: messages[field] for field in invalid_fields}
        return render_account(current, values=values, errors=errors, status=400)

    save_profile(current, fields)
    flash(
        "Изпратихте профила за преглед." if current.role == "specialist" else "Промените са запазени.",
        "profile_success",
    )
    return redirect(url_for("auth.account"), code=303)


def render_account(account, *, profile=None, values=None, errors=None, settings_error=None, status=200):
    if profile is None:
        profile = get_profile(account.id)
    saved_values = {key: value for key, value in profile.items() if value is not None}
    review = latest_profile_review(account.id) if account.role == "specialist" else None
    editor_values = {**saved_values, "display_name": account.display_name}
    if review and review["status"] in ("pending", "rejected"):
        editor_values.update(review["details"])
    return render_template(
        "account.html",
        account=account,
        values=editor_values if values is None else values,
        approved_profile={**saved_values, "display_name": account.display_name},
        needs_specialist_name=account.role == "specialist" and lacks_specialist_name(account.display_name),
        volunteer_status=saved_values.get("volunteer_status"),
        review=review,
        delivery_labels=DELIVERY_LABELS,
        map_center=localities.BURGAS_CENTER,
        email=saved_values.get("email", ""),
        unused_visits=saved_values.get("unused_visits", 0),
        errors=errors,
        settings_error=settings_error,
    ), status


SETTINGS_VALIDATION_MESSAGES = {
    "current_password": "Въведете настоящата си парола.",
    "email": "Въведете валиден имейл.",
    "new_password": "Новата парола трябва да е поне 8 знака.",
    "confirm_password": "Повторете новата парола. Двете пароли трябва да съвпадат.",
    "confirmed": "Потвърдете, че искате да закриете профила.",
}


@routes.post("/account/settings/email")
def change_email():
    return account_settings("email", EmailSettings, "Имейлът е променен. Влезте с новия си имейл.")


@routes.post("/account/settings/password")
def change_password():
    return account_settings("password", PasswordSettings, "Паролата е променена. Влезте с новата си парола.")


@routes.post("/account/settings/close")
def close_account():
    return account_settings("close", ClosureSettings, "Профилът ви е закрит.")


def account_settings(action, model, success):
    current = current_account()
    if current is None:
        abort(401, "Влезте в профила си, за да продължите.")
    if current.role not in ("person", "specialist"):
        abort(403, "Профилът ви няма достъп до това действие.")

    try:
        fields = model.model_validate(request.form.to_dict())
    except ValidationError as error:
        field = error.errors(include_url=False, include_context=False, include_input=False)[0]["loc"][0]
        return render_account(current, settings_error=(action, SETTINGS_VALIDATION_MESSAGES[field]), status=400)

    limit_bucket = enforce_auth_limit("settings", str(current.id))
    try:
        failure = update_account_settings(current, fields, session_digest(request.cookies.get(COOKIE_NAME)), limit_bucket)
    except UniqueViolation as error:
        if error.diag.constraint_name != "accounts_email_key":
            raise
        failure = ("Този имейл вече се използва.", 409)
    if failure:
        message, status = failure
        return render_account(current, settings_error=(action, message), status=status)
    return sign_out_response(success)


def unresolved_booking_id(connection, account_id):
    """Find the first upcoming or ongoing booking. The caller locks the account."""
    booking = connection.execute(
        """
        SELECT b.id FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
        WHERE (b.person_id = %s OR s.specialist_id = %s)
          AND s.cancelled_at IS NULL AND s.ends_at > clock_timestamp()
        ORDER BY s.starts_at, b.id
        LIMIT 1
        """,
        (account_id, account_id),
    ).fetchone()
    return booking[0] if booking else None


def update_account_settings(account, fields, digest, limit_bucket):
    with db.connect() as connection:
        # Booking and checkout take shared account locks before they create reservations.
        locked = connection.execute(
            "SELECT password_hash FROM accounts WHERE id = %s AND status <> 'disabled' FOR UPDATE",
            (account.id,),
        ).fetchone()
        signed_in = locked and connection.execute(
            """
            SELECT 1 FROM web_sessions
            WHERE account_id = %s AND token_digest = %s AND expires_at > clock_timestamp()
            """,
            (account.id, digest),
        ).fetchone()
        if not signed_in:
            abort(401, "Сесията ви е изтекла. Влезте отново.")
        if not db.verify_password(fields.current_password, locked[0]):
            return "Настоящата парола е неправилна.", 403

        if isinstance(fields, EmailSettings):
            connection.execute("UPDATE accounts SET email = %s WHERE id = %s", (fields.email, account.id))
        elif isinstance(fields, PasswordSettings):
            connection.execute(
                "UPDATE accounts SET password_hash = %s WHERE id = %s",
                (db.hash_password(fields.new_password), account.id),
            )
        else:
            if unresolved_booking_id(connection, account.id) is not None:
                return "Профилът има предстоящ или текущ час. Уговорете отмяната му или изчакайте да приключи.", 409
            if course_refunds.outstanding(connection, account.id, account.role):
                return "Имате неизползвани предплатени посещения. Свържете се с администратора за възстановяване.", 409
            if account.role == "specialist":
                course_support.retire_specialist_requests(connection, account.id)
            connection.execute("UPDATE accounts SET status = 'disabled' WHERE id = %s", (account.id,))

        connection.execute("DELETE FROM web_sessions WHERE account_id = %s", (account.id,))
        connection.execute("DELETE FROM auth_attempt_limits WHERE bucket = %s", (limit_bucket,))
    return None


def renew_form_session():
    # Anonymous donation ownership belongs to the browser across sign-in and sign-out.
    donation_state = {
        key: session[key] for key in DONATION_SESSION_KEYS if key in session
    }
    session.clear()
    session.update(donation_state)


@routes.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_login()

    try:
        fields = LoginFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_login("Въведете валиден имейл и парола.", status=400)
    token = open_session(fields.email, fields.password, request.cookies.get(COOKIE_NAME))
    if token is None:
        return render_login("Невалиден имейл или парола.", email=fields.email, status=401)

    renew_form_session()
    filter_keys = ("day", "kind", "specialist", "time", "other_than", "delivery")
    filters = {key: request.args[key] for key in filter_keys if key in request.args}
    if request.args.get("continue_to") == "support":
        destination = url_for("checkout.courses", _anchor="support")
    else:
        destination = url_for("slots.dashboard", **filters)
    response = redirect(destination, code=303)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=True,
        samesite="Strict",
        secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"],
    )
    return response


@routes.post("/logout")
def logout():
    revoke_session(request.cookies.get(COOKIE_NAME))
    return sign_out_response()


def sign_out_response(message=None):
    renew_form_session()
    if message:
        flash(message, "settings_success")
    response = redirect(url_for("auth.login"), code=303)
    response.delete_cookie(
        COOKIE_NAME,
        httponly=True,
        samesite="Strict",
        secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"],
    )
    return response
