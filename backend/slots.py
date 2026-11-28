"""Publish and reserve simulated appointments and show sponsor fund totals."""

from datetime import UTC, date, datetime
from typing import Literal, NamedTuple

from flask import (
    Blueprint,
    abort,
    flash,
    get_flashed_messages,
    redirect,
    render_template,
    request,
    url_for,
)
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
BookingKind = Literal["standard", "reduced", "sponsored", "specialist_donated"]


class Rates(NamedTuple):
    label: str
    person_cents: int
    specialist_cents: int
    fund_cents: int = 0


BOOKING_TYPES = {
    "standard": Rates("Стандартен", 4_000, 4_000),
    "reduced": Rates("Намален", 2_000, 2_000),
    "sponsored": Rates("Финансиран", 100, 4_000, 4_000),
    "specialist_donated": Rates("Дарен от специалист", 0, 0),
}


class InsufficientFunds(Exception):
    """The simulated fund cannot pay for the reservation."""


class SlotFields(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    kind: BookingKind = "standard"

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


class SlotFilters(BaseModel):
    day: date | None = None
    kind: BookingKind | None = None

    @field_validator("day", mode="before")
    @classmethod
    def parse_day(cls, value):
        if value is None:
            return None
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Use YYYY-MM-DD.")
        return parsed


def read_slot_filters():
    try:
        return SlotFilters(day=request.args.get("day") or None, kind=request.args.get("kind") or None)
    except ValidationError:
        abort(400, "Изберете валидна дата (UTC) и вид на часа.")


@routes.app_template_filter("euro")
def format_euro(cents):
    euros, remainder = divmod(cents, 100)
    return f"{euros},{remainder:02d} €" if remainder else f"{euros} €"


def get_specialist_slots(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT s.id, s.kind, s.starts_at, s.ends_at, b.id IS NOT NULL AS booked
            FROM slots AS s LEFT JOIN bookings AS b ON b.slot_id = s.id
            WHERE s.specialist_id = %s AND s.starts_at > now()
            ORDER BY s.starts_at
            """,
            (account_id,),
        ).fetchall()


def get_person_slots(account_id, filters):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        available = cursor.execute(
            """
            SELECT s.id, s.kind, s.starts_at, s.ends_at, a.display_name AS specialist,
                   (s.kind <> 'sponsored' OR EXISTS (
                       SELECT 1 FROM sponsor_funds AS f
                       JOIN accounts AS sponsor ON sponsor.id = f.sponsor_id
                       WHERE sponsor.email = %(sponsor)s AND sponsor.role = 'sponsor'
                         AND f.balance_cents >= %(fund_cents)s
                   )) AS can_reserve
            FROM slots AS s JOIN accounts AS a ON a.id = s.specialist_id
            WHERE s.starts_at > now()
              AND NOT EXISTS (SELECT 1 FROM bookings AS b WHERE b.slot_id = s.id)
              AND (%(day)s::date IS NULL OR (s.starts_at AT TIME ZONE 'UTC')::date = %(day)s)
              AND (%(kind)s::text IS NULL OR s.kind = %(kind)s)
            ORDER BY s.starts_at
            """,
            {
                "sponsor": db.DEMO_SPONSOR_EMAIL,
                "fund_cents": BOOKING_TYPES["sponsored"].fund_cents,
                "day": filters.day,
                "kind": filters.kind,
            },
        ).fetchall()
        reservations = cursor.execute(
            """
            SELECT s.id, s.kind, s.starts_at, s.ends_at, a.display_name AS specialist,
                   b.person_charge_cents, b.specialist_payment_cents
            FROM bookings AS b
            JOIN slots AS s ON s.id = b.slot_id
            JOIN accounts AS a ON a.id = s.specialist_id
            WHERE b.person_id = %s
            ORDER BY s.starts_at
            """,
            (account_id,),
        ).fetchall()
    return available, reservations


def get_sponsor_totals(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT f.balance_cents, count(e.booking_id) AS funded_count
            FROM sponsor_funds AS f LEFT JOIN funding_entries AS e ON e.fund_id = f.id
            WHERE f.sponsor_id = %s
            GROUP BY f.id
            """,
            (account_id,),
        ).fetchone()


def create_slot(specialist_id, fields):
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
            SELECT %s, %s, %s, %s
            WHERE %s > clock_timestamp()
              AND NOT EXISTS (
                SELECT 1 FROM slots
                WHERE specialist_id = %s AND starts_at < %s AND ends_at > %s
              )
            RETURNING id
            """,
            (
                specialist_id, fields.starts_at, fields.ends_at, fields.kind, fields.starts_at,
                specialist_id, fields.ends_at, fields.starts_at,
            ),
        ).fetchone()
    return result[0] if result else None


def reserve_slot(person_id, slot_id):
    with db.connect() as connection:
        slot = connection.execute("SELECT kind FROM slots WHERE id = %s", (slot_id,)).fetchone()
        if slot is None:
            return None
        kind = slot[0]
        rates = BOOKING_TYPES[kind]
        booking = connection.execute(
            """
            INSERT INTO bookings (slot_id, person_id, person_charge_cents, specialist_payment_cents)
            SELECT s.id, a.id, %s, %s
            FROM slots AS s JOIN accounts AS a ON a.id = %s AND a.role = 'person'
            WHERE s.id = %s AND s.kind = %s AND s.starts_at > clock_timestamp()
            ON CONFLICT (slot_id) DO NOTHING
            RETURNING id
            """,
            (rates.person_cents, rates.specialist_cents, person_id, slot_id, kind),
        ).fetchone()
        if booking is None:
            return None

        if rates.fund_cents:
            # Competing slots serialize on the fund row. An exception rolls back the booking too.
            fund = connection.execute(
                """
                UPDATE sponsor_funds AS f SET balance_cents = f.balance_cents - %s
                FROM accounts AS a
                WHERE f.sponsor_id = a.id AND a.email = %s AND a.role = 'sponsor'
                  AND f.balance_cents >= %s
                RETURNING f.id
                """,
                (rates.fund_cents, db.DEMO_SPONSOR_EMAIL, rates.fund_cents),
            ).fetchone()
            if fund is None:
                raise InsufficientFunds
            connection.execute(
                "INSERT INTO funding_entries (booking_id, fund_id, amount_cents) VALUES (%s, %s, %s)",
                (booking[0], fund[0], rates.fund_cents),
            )
        return booking[0]


def render_dashboard(account, error=None, code=200, values=None):
    visible_slots, reservations = [], []
    fund = None
    filter_values = {}
    if account.role == "specialist":
        visible_slots = get_specialist_slots(account.id)
    elif account.role == "person":
        filters = read_slot_filters()
        visible_slots, reservations = get_person_slots(account.id, filters)
        filter_values = filters.model_dump(mode="json", exclude_none=True)
    elif account.role == "sponsor":
        fund = get_sponsor_totals(account.id)
    return render_template(
        "slots.html",
        account=account,
        slots=visible_slots,
        reservations=reservations,
        booking_types=BOOKING_TYPES,
        fund=fund,
        filter_values=filter_values,
        error=error,
        values=values or {},
    ), code


@routes.before_request
def discard_previous_confirmation():
    if request.method == "POST":
        get_flashed_messages(category_filter=["success"])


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
    except ValidationError as error:
        if any(issue["loc"] == ("kind",) for issue in error.errors()):
            return render_dashboard(account, "Изберете валиден вид на часа.", 400, values)
        return render_dashboard(
            account, "Изберете бъдещо начало и край след началото.", 400, values
        )
    if create_slot(account.id, fields) is None:
        return render_dashboard(
            account, "Този интервал вече е зает или е започнал.", 409, values
        )
    flash("Часът е публикуван.", "success")
    return redirect(url_for("slots.dashboard"), code=303)


@routes.post("/slots/<int:slot_id>/reserve")
def reserve(slot_id):
    account = auth.require_role("person")
    auth.require_csrf()
    filters = read_slot_filters()
    try:
        target = ReservationTarget(slot_id=slot_id)
    except ValidationError:
        abort(404, "Този час не съществува.")
    try:
        booking_id = reserve_slot(account.id, target.slot_id)
    except InsufficientFunds:
        abort(409, "Няма достатъчно средства във фонда за този час.")
    if booking_id is None:
        abort(409, "Този час вече не е наличен.")
    flash("Резервацията е потвърдена.", "success")
    return redirect(
        url_for("slots.dashboard", **filters.model_dump(mode="json", exclude_none=True)), code=303
    )
