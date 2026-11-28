"""Publish and reserve a simulated standard appointment."""

from datetime import UTC, datetime

from flask import Blueprint, abort, redirect, render_template, request, url_for
from psycopg.rows import dict_row
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from backend import auth, db

routes = Blueprint("slots", __name__)
STANDARD_PRICE_CENTS = 4_000


class SlotFields(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def parse_utc(cls, value):
        try:
            parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except TypeError as error:
            raise ValueError("Enter a date and time.") from error
        return parsed.replace(tzinfo=UTC)

    @model_validator(mode="after")
    def order_times(self):
        if self.starts_at <= datetime.now(UTC) or self.ends_at <= self.starts_at:
            raise ValueError("Choose a future start and a later end.")
        return self


class ReservationTarget(BaseModel):
    slot_id: int = Field(ge=1, le=2**63 - 1)


def get_specialist_slots(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT s.id, s.starts_at, s.ends_at, b.id IS NOT NULL AS booked
            FROM slots AS s LEFT JOIN bookings AS b ON b.slot_id = s.id
            WHERE s.specialist_id = %s AND s.kind = 'standard' AND s.starts_at > now()
            ORDER BY s.starts_at
            """,
            (account_id,),
        ).fetchall()


def get_person_slots(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        available = cursor.execute(
            """
            SELECT s.id, s.starts_at, s.ends_at, a.display_name AS specialist
            FROM slots AS s JOIN accounts AS a ON a.id = s.specialist_id
            WHERE s.kind = 'standard' AND s.starts_at > now()
              AND NOT EXISTS (SELECT 1 FROM bookings AS b WHERE b.slot_id = s.id)
            ORDER BY s.starts_at
            """
        ).fetchall()
        reservations = cursor.execute(
            """
            SELECT s.id, s.starts_at, s.ends_at, a.display_name AS specialist
            FROM bookings AS b
            JOIN slots AS s ON s.id = b.slot_id
            JOIN accounts AS a ON a.id = s.specialist_id
            WHERE b.person_id = %s AND s.kind = 'standard'
            ORDER BY s.starts_at
            """,
            (account_id,),
        ).fetchall()
    return available, reservations


def create_standard_slot(specialist_id, fields):
    with db.connect() as connection:
        # Serialize overlapping slot checks for a specialist even with simultaneous requests.
        owner = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND role = 'specialist' FOR NO KEY UPDATE",
            (specialist_id,),
        ).fetchone()
        if owner is None:
            return None
        result = connection.execute(
            """
            INSERT INTO slots (specialist_id, starts_at, ends_at, kind)
            SELECT %s, %s, %s, 'standard'
            WHERE %s > clock_timestamp()
              AND NOT EXISTS (
                SELECT 1 FROM slots
                WHERE specialist_id = %s AND starts_at < %s AND ends_at > %s
              )
            RETURNING id
            """,
            (
                specialist_id, fields.starts_at, fields.ends_at, fields.starts_at,
                specialist_id, fields.ends_at, fields.starts_at,
            ),
        ).fetchone()
    return result[0] if result else None


def reserve_standard_slot(person_id, slot_id):
    with db.connect() as connection:
        result = connection.execute(
            """
            INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
            SELECT s.id, a.id, %s, %s
            FROM slots AS s JOIN accounts AS a ON a.id = %s AND a.role = 'person'
            WHERE s.id = %s AND s.kind = 'standard' AND s.starts_at > now()
            ON CONFLICT (slot_id) DO NOTHING
            RETURNING id
            """,
            (STANDARD_PRICE_CENTS, STANDARD_PRICE_CENTS, person_id, slot_id),
        ).fetchone()
    return result[0] if result else None


def render_dashboard(account, error=None, code=200, values=None):
    visible_slots, reservations = [], []
    if account.role == "specialist":
        visible_slots = get_specialist_slots(account.id)
    if account.role == "person":
        visible_slots, reservations = get_person_slots(account.id)
    return render_template(
        "slots.html",
        account=account,
        slots=visible_slots,
        reservations=reservations,
        error=error,
        values=values or {},
    ), code


@routes.get("/slots")
def dashboard():
    account = auth.current_account()
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    return render_dashboard(account)


@routes.post("/slots")
def publish():
    account = auth.require_role("specialist")
    auth.require_csrf()
    values = request.form.to_dict()
    try:
        fields = SlotFields.model_validate(values)
    except ValidationError:
        return render_dashboard(
            account, "Изберете бъдещо начало и край след началото.", 400, values
        )
    if create_standard_slot(account.id, fields) is None:
        return render_dashboard(
            account, "Този интервал вече е зает или е започнал.", 409, values
        )
    return redirect(url_for("slots.dashboard"), code=303)


@routes.post("/slots/<int:slot_id>/reserve")
def reserve(slot_id):
    account = auth.require_role("person")
    auth.require_csrf()
    try:
        target = ReservationTarget(slot_id=slot_id)
    except ValidationError:
        abort(404, "Този час не съществува.")
    if reserve_standard_slot(account.id, target.slot_id) is None:
        abort(409, "Този час вече не е наличен.")
    return redirect(url_for("slots.dashboard"), code=303)
