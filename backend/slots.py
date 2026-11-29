"""Publish and reserve simulated appointments and show sponsor fund totals."""

from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta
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

from backend import auth, course_support, db, funding, localities

routes = Blueprint("slots", __name__)
BookingKind = Literal["standard", "reduced", "sponsored", "specialist_donated"]
Delivery = Literal["in_person", "online"]


class Rates(NamedTuple):
    label: str
    person_cents: int
    specialist_cents: int
    fund_cents: int = 0


PLATFORM_FEE_CENTS = 100


BOOKING_TYPES = {
    "standard": Rates("Стандартен", 4_000, 4_000),
    "reduced": Rates("Намален", 2_000, 2_000),
    "sponsored": Rates("Финансиран", PLATFORM_FEE_CENTS, 4_000, 4_000),
    "specialist_donated": Rates("Дарен от специалист", PLATFORM_FEE_CENTS, 0),
}
PUBLISHABLE_KINDS = ("standard", "reduced", "specialist_donated")
RESERVATION_HISTORY_PAGE_SIZE = 20


class InsufficientFunds(Exception):
    """The simulated fund cannot pay for the reservation."""


class BookingLocationChanged(Exception):
    """The approved office differs from the checkout review."""


class InvalidDelivery(Exception):
    """The slot format is outside the specialist's approved profile."""


class SlotFields(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    kind: Literal["standard", "reduced", "specialist_donated"] = "standard"
    delivery: Delivery | None = None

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


class DirectoryFilters(BaseModel):
    available: Literal["1"] | None = None
    delivery: Delivery | None = None
    profile: Literal["specialist", "volunteer"] = "specialist"


class CancellationFields(BaseModel):
    confirmed: Literal["yes"]


class ReservationHistoryFields(BaseModel):
    page: int = Field(default=1, ge=1, le=1_000_000)


class SlotFilters(BaseModel):
    day: date | None = None
    kind: BookingKind | None = None
    specialist: int | None = Field(default=None, ge=1, le=2**63 - 1)
    time: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    other_than: int | None = Field(default=None, ge=1, le=2**63 - 1)
    delivery: Delivery | None = None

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
        return SlotFilters(
            day=request.args.get("day") or None,
            kind=request.args.get("kind") or None,
            specialist=request.args.get("specialist") or None,
            time=request.args.get("time") or None,
            other_than=request.args.get("other_than") or None,
            delivery=request.args.get("delivery") or None,
        )
    except ValidationError:
        abort(400, "Проверете специалиста, датата, началния час (UTC), вида и формата.")


@routes.app_template_filter("euro")
def format_euro(cents, language="bg"):
    euros, remainder = divmod(int(cents), 100)
    if language == "en":
        return f"€{euros}.{remainder:02d}" if remainder else f"€{euros}"
    return f"{euros},{remainder:02d} €" if remainder else f"{euros} €"


@routes.app_template_filter("slot_total")
def slot_total(kind):
    return BOOKING_TYPES[kind].person_cents


@routes.app_template_filter("slot_clock")
def slot_clock(value):
    return value.astimezone(UTC).strftime("%H:%M")


def get_specialist_slots(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT s.id, CASE WHEN s.kind = 'sponsored' THEN 'standard' ELSE s.kind END AS kind,
                   s.delivery, s.starts_at, s.ends_at, s.cancelled_at,
                   b.id AS booking_id, person.display_name AS participant
            FROM slots AS s
            LEFT JOIN bookings AS b ON b.slot_id = s.id
            LEFT JOIN accounts AS person ON person.id = b.person_id
            WHERE s.specialist_id = %s AND s.starts_at > now()
            ORDER BY s.starts_at
            """,
            (account_id,),
        ).fetchall()


MONTH_NAMES = (
    "Януари", "Февруари", "Март", "Април", "Май", "Юни",
    "Юли", "Август", "Септември", "Октомври", "Ноември", "Декември",
)

OPEN_SLOT = """
    s.starts_at > now() AND s.cancelled_at IS NULL
    AND NOT EXISTS (SELECT 1 FROM bookings AS b WHERE b.slot_id = s.id)
"""

ELIGIBLE_FUNDS = """
    FROM sponsor_funds AS f
    LEFT JOIN accounts AS sponsor ON sponsor.id = f.sponsor_id
    WHERE f.sponsor_id IS NULL OR (sponsor.role = 'sponsor' AND sponsor.status = 'active')
"""

FUNDED_SLOT = f"""
    (s.kind <> 'sponsored' OR (
        SELECT COALESCE(sum(f.balance_cents), 0) {ELIGIBLE_FUNDS}
    ) >= %(fund_cents)s)
"""

PERSON_SLOT_AVAILABILITY = f"""
    SELECT s.id, s.kind, s.delivery, s.starts_at, s.ends_at, s.specialist_id, a.display_name AS specialist,
           {FUNDED_SLOT} AS can_reserve
    FROM slots AS s JOIN accounts AS a ON a.id = s.specialist_id
    LEFT JOIN account_profiles AS p ON p.account_id = a.id
    WHERE a.role = 'specialist' AND a.status = 'active' AND {OPEN_SLOT}
      AND ({localities.BURGAS_PROFILE})
      AND (%(has_voucher)s OR s.kind NOT IN ('specialist_donated', 'sponsored'))
      AND s.starts_at BETWEEN %(start)s AND %(end)s
      AND (%(kind)s::text IS NULL OR s.kind = %(kind)s)
      AND (%(delivery)s::text IS NULL OR s.delivery = %(delivery)s)
      AND (%(specialist)s::bigint IS NULL OR s.specialist_id = %(specialist)s)
      AND (%(other_than)s::bigint IS NULL OR s.specialist_id <> %(other_than)s)
      AND (%(time)s::time IS NULL OR (date_trunc('minute', s.starts_at AT TIME ZONE 'UTC'))::time = %(time)s)
"""


def browse_month(selected, today):
    value = request.args.get("month")
    if value:
        try:
            requested = date.fromisoformat(value + "-01")
        except ValueError:
            abort(400, "Изберете валиден месец.")
        if requested.isoformat()[:7] != value:
            abort(400, "Изберете валиден месец.")
        return requested
    return (selected or today).replace(day=1)


def month_calendar(month, today, counts):
    days_in_month = monthrange(month.year, month.month)[1]
    previous = month - timedelta(days=1) if month > today.replace(day=1) else None
    last = month.replace(day=days_in_month)
    next_month = last + timedelta(days=1) if last < date.max else None
    days = [month.replace(day=number) for number in range(1, days_in_month + 1)]
    cells = [None] * month.weekday() + [(day, counts.get(day, 0)) for day in days]
    cells.extend([None] * (6 - last.weekday()))
    return {
        "value": month.isoformat()[:7],
        "title": f"{MONTH_NAMES[month.month - 1]} {month.year}",
        "previous": previous.isoformat()[:7] if previous else None,
        "next": next_month.isoformat()[:7] if next_month else None,
        "weeks": [cells[index:index + 7] for index in range(0, len(cells), 7)],
        "has_openings": bool(counts),
    }


def has_first_session_voucher(connection, person_id):
    return connection.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM checkout_promotions AS p
            WHERE p.person_id = %(person)s AND p.kind = 'voucher' AND p.active_until > clock_timestamp()
              AND NOT EXISTS (
                  SELECT 1 FROM participant_orders AS o
                  WHERE o.promotion_id = p.id AND o.status = 'credited' AND o.released_at IS NULL
              )
        ) AND NOT EXISTS (
            SELECT 1 FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
            WHERE b.person_id = %(person)s AND s.cancelled_at IS NULL
        )
        """,
        {"person": person_id},
    ).fetchone()[0]


def availability_parameters(filters, first, last, has_voucher):
    return {
        "fund_cents": BOOKING_TYPES["sponsored"].fund_cents,
        "has_voucher": has_voucher,
        "kind": filters.kind,
        "delivery": filters.delivery,
        "specialist": filters.specialist,
        "other_than": filters.other_than,
        "time": filters.time,
        "start": datetime.combine(first, time.min, UTC),
        "end": datetime.combine(last, time.max, UTC),
    }


def month_openings(connection, filters, month, has_voucher):
    last = month.replace(day=monthrange(month.year, month.month)[1])
    with connection.cursor() as cursor:
        return dict(cursor.execute(
            """
            SELECT (starts_at AT TIME ZONE 'UTC')::date, count(*)
            FROM (
            """ + PERSON_SLOT_AVAILABILITY + """
            ) AS candidate WHERE can_reserve
            GROUP BY 1
            """,
            availability_parameters(filters, month, last, has_voucher),
        ))


PARTICIPANT_RESERVATIONS = """
    SELECT s.id, s.kind, s.delivery, s.starts_at, s.ends_at, s.cancelled_at, s.specialist_id,
           a.display_name AS specialist, a.status AS specialist_status,
           b.office_city AS city, b.office_address, b.office_directions,
           b.id AS booking_id, b.person_charge_cents,
           (s.starts_at AT TIME ZONE 'UTC')::date AS utc_day,
           to_char(s.starts_at AT TIME ZONE 'UTC', 'HH24:MI') AS utc_time
    FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
    JOIN accounts AS a ON a.id = s.specialist_id
    WHERE b.person_id = %s
"""


def get_person_slots(account_id, filters, month):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        has_voucher = has_first_session_voucher(connection, account_id)
        counts = month_openings(connection, filters, month, has_voucher)
        available = []
        if filters.day is not None:
            available = cursor.execute(
                PERSON_SLOT_AVAILABILITY + " ORDER BY s.starts_at, s.id",
                availability_parameters(filters, filters.day, filters.day, has_voucher),
            ).fetchall()
        reservations = cursor.execute(
            PARTICIPANT_RESERVATIONS + """
                AND s.ends_at > statement_timestamp()
                ORDER BY s.starts_at, b.id
            """,
            (account_id,),
        ).fetchall()
    return available, reservations, counts


def get_sponsor_totals(account_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT f.balance_cents,
                   count(s.id) FILTER (WHERE s.cancelled_at IS NULL) AS funded_count,
                   COALESCE(sum(e.amount_cents) FILTER (WHERE s.cancelled_at IS NULL), 0)
                       + (SELECT COALESCE(sum(amount_cents), 0) FROM net_course_funding_entries WHERE fund_id = f.id)
                       AS funded_cents,
                   (SELECT count(*) FROM net_course_funding_entries WHERE fund_id = f.id AND amount_cents > 0) AS funded_courses
            FROM sponsor_funds AS f
            LEFT JOIN funding_entries AS e ON e.fund_id = f.id
            LEFT JOIN bookings AS b ON b.id = e.booking_id
            LEFT JOIN slots AS s ON s.id = b.slot_id
            WHERE f.sponsor_id = %s
            GROUP BY f.id
            """,
            (account_id,),
        ).fetchone()


def create_slot(specialist_id, fields):
    with db.connect() as connection:
        # Serialize overlapping slot checks for a specialist even with simultaneous requests.
        owner = connection.execute(
            """
            SELECT id FROM accounts
            WHERE id = %s AND role = 'specialist' AND status = 'active'
            FOR NO KEY UPDATE
            """,
            (specialist_id,),
        ).fetchone()
        if owner is None:
            return None
        profile = connection.execute("SELECT delivery FROM account_profiles WHERE account_id = %s", owner).fetchone()
        approved_delivery = profile[0] if profile else "in_person"
        delivery = fields.delivery or ("online" if approved_delivery == "online" else "in_person")
        if approved_delivery not in (delivery, "both"):
            raise InvalidDelivery
        result = connection.execute(
            """
            INSERT INTO slots (specialist_id, starts_at, ends_at, kind, delivery)
            SELECT %s, %s, %s, %s, %s
            WHERE %s > clock_timestamp()
              AND NOT EXISTS (
                SELECT 1 FROM slots
                WHERE specialist_id = %s AND starts_at < %s AND ends_at > %s
                  AND cancelled_at IS NULL
              )
            RETURNING id
            """,
            (
                specialist_id, fields.starts_at, fields.ends_at, fields.kind, delivery, fields.starts_at,
                specialist_id, fields.ends_at, fields.starts_at,
            ),
        ).fetchone()
    return result[0] if result else None


def lock_sponsor_funds(connection, *, exclusive_accounts=False):
    # Lock sponsor accounts before their funds, in a stable order shared with admin writes.
    account_lock = "FOR NO KEY UPDATE OF a" if exclusive_accounts else "FOR SHARE OF a"
    sponsor_ids = [
        account_id
        for (account_id,) in connection.execute(
            f"""
            SELECT a.id
            FROM accounts AS a JOIN sponsor_funds AS f ON f.sponsor_id = a.id
            WHERE a.role = 'sponsor' AND a.status = 'active'
            ORDER BY a.id {account_lock}
            """
        )
    ]
    return connection.execute(
        """
        SELECT id, balance_cents FROM sponsor_funds
        WHERE sponsor_id IS NULL OR sponsor_id = ANY(%s)
        ORDER BY sponsor_id NULLS LAST FOR UPDATE
        """,
        (sponsor_ids,),
    ).fetchall()


VOUCHER_STILL_ELIGIBLE_FOR_HOLD = """
    (p.kind <> 'voucher' OR NOT EXISTS (
        SELECT 1 FROM bookings AS b JOIN slots AS booked ON booked.id = b.slot_id
        WHERE b.person_id = p.person_id AND booked.cancelled_at IS NULL
          AND booked.starts_at <= statement_timestamp()
    ))
"""


RESERVED_DRAW_BUDGET = f"""
    SELECT COALESCE(sum(CASE
        WHEN o.id IS NULL THEN COALESCE(p.support_budget_cents, p.draw_budget_cents)
        WHEN s.starts_at > clock_timestamp() AND s.cancelled_at IS NULL THEN
            GREATEST(COALESCE(p.support_budget_cents, p.draw_budget_cents) - COALESCE((
                SELECT sum(e.amount_cents) FROM funding_entries AS e WHERE e.booking_id = o.booking_id
            ), 0), 0)
        ELSE 0
    END), 0)
    FROM checkout_promotions AS p JOIN accounts AS a ON a.id = p.person_id
    LEFT JOIN participant_orders AS o ON o.promotion_id = p.id
        AND o.status = 'credited' AND o.released_at IS NULL
    LEFT JOIN slots AS s ON s.id = o.slot_id
    WHERE COALESCE(p.support_budget_cents, p.draw_budget_cents) IS NOT NULL AND a.status = 'active'
      AND p.id IS DISTINCT FROM %(excluding)s::bigint AND p.active_until > clock_timestamp()
      AND {VOUCHER_STILL_ELIGIBLE_FOR_HOLD}
      AND {course_support.OFFER_COURSE_AVAILABLE}
"""


def reserved_draw_budget(connection, *, excluding=None):
    return connection.execute(RESERVED_DRAW_BUDGET, {"excluding": excluding}).fetchone()[0]


def debit_sponsor_funds(connection, booking_id, amount_cents, *, course_order_id=None, promotion_id=None):
    funds = lock_sponsor_funds(connection)
    if sum(balance for _, balance in funds) - reserved_draw_budget(connection, excluding=promotion_id) < amount_cents:
        raise InsufficientFunds

    remaining = amount_cents
    for fund_id, balance in funds:
        if not balance:
            continue
        contribution = min(remaining, balance)
        connection.execute(
            "UPDATE sponsor_funds SET balance_cents = balance_cents - %s WHERE id = %s",
            (contribution, fund_id),
        )
        if course_order_id:
            connection.execute(
                "INSERT INTO course_funding_entries (order_id, fund_id, amount_cents) VALUES (%s, %s, %s)",
                (course_order_id, fund_id, contribution),
            )
        else:
            connection.execute(
                "INSERT INTO funding_entries (booking_id, fund_id, amount_cents) VALUES (%s, %s, %s)",
                (booking_id, fund_id, contribution),
            )
        remaining -= contribution
        if remaining == 0:
            break


def booking_location(delivery, city, address, directions):
    if delivery != "in_person" or not address:
        return [None, None, None]
    return [city or localities.BURGAS, address, directions or ""]


def reserve_in_transaction(
    connection, person_id, slot_id, rates_for_kind, *, promotion_id=None, expected_location=None
):
    # Serialize overlap checks and checkout state changes for the same participant.
    connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (person_id,))
    slot = connection.execute(
        "SELECT kind, specialist_id FROM slots WHERE id = %s", (slot_id,)
    ).fetchone()
    if slot is None:
        return None
    kind, specialist_id = slot
    participants = dict(connection.execute(
        """
        SELECT id, role FROM accounts
        WHERE id IN (%s, %s) AND status = 'active'
        ORDER BY id FOR SHARE
        """,
        (person_id, specialist_id),
    ))
    if participants != {person_id: "person", specialist_id: "specialist"}:
        return None

    available = connection.execute(
        """
        SELECT s.delivery, p.city, p.office_address, p.office_directions
        FROM slots AS s LEFT JOIN account_profiles AS p ON p.account_id = s.specialist_id
        WHERE s.id = %s AND s.starts_at > clock_timestamp() AND s.cancelled_at IS NULL
        FOR UPDATE OF s
        """,
        (slot_id,),
    ).fetchone()
    if available is None:
        return None

    location = booking_location(*available)
    if expected_location is not None and expected_location != location:
        raise BookingLocationChanged

    rates = rates_for_kind(kind)
    booking = connection.execute(
        """
        INSERT INTO bookings (
            slot_id, person_id, person_charge_cents, specialist_payment_cents,
            office_city, office_address, office_directions
        )
        SELECT s.id, %(person_id)s, %(charge)s, %(payment)s,
               %(city)s, %(address)s, %(directions)s
        FROM slots AS s
        WHERE s.id = %(slot_id)s AND s.starts_at > clock_timestamp()
          AND NOT EXISTS (
            SELECT 1 FROM bookings AS b JOIN slots AS reserved ON reserved.id = b.slot_id
            WHERE b.person_id = %(person_id)s AND reserved.cancelled_at IS NULL
              AND reserved.starts_at < s.ends_at AND reserved.ends_at > s.starts_at
          )
        ON CONFLICT (slot_id) DO NOTHING
        RETURNING id
        """,
        {
            "person_id": person_id, "charge": rates.person_cents,
            "payment": rates.specialist_cents,
            "slot_id": slot_id,
            "city": location[0],
            "address": location[1],
            "directions": location[2],
        },
    ).fetchone()
    if booking is None:
        return None

    if rates.fund_cents:
        debit_sponsor_funds(connection, booking[0], rates.fund_cents, promotion_id=promotion_id)
    return booking[0]


def cancel_slot(specialist_id, slot_id):
    with db.connect() as connection:
        owner = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND role = 'specialist' AND status = 'active' FOR SHARE",
            (specialist_id,),
        ).fetchone()
        if owner is None:
            abort(403, "Този профил няма достъп до отмяна на часове.")

        slot = connection.execute(
            "SELECT id FROM slots WHERE id = %s AND specialist_id = %s FOR UPDATE",
            (slot_id, specialist_id),
        ).fetchone()
        if slot is None:
            abort(404, "Този час не съществува.")
        cancelled = connection.execute(
            """
            UPDATE slots SET cancelled_at = clock_timestamp()
            WHERE id = %s AND starts_at > clock_timestamp() AND cancelled_at IS NULL
            RETURNING id
            """,
            (slot_id,),
        ).fetchone()
        if cancelled is None:
            abort(409, "Часът вече е отменен или е започнал.")

        connection.execute(
            """
            UPDATE participant_orders SET released_at = clock_timestamp()
            WHERE booking_id = (SELECT id FROM bookings WHERE slot_id = %s)
            """,
            (slot_id,),
        )

        # Keep the original entries for history. Lock funds in the same order as booking.
        refunds = connection.execute(
            """
            SELECT f.id, e.amount_cents
            FROM bookings AS b JOIN funding_entries AS e ON e.booking_id = b.id
            JOIN sponsor_funds AS f ON f.id = e.fund_id
            WHERE b.slot_id = %s
            ORDER BY f.sponsor_id FOR UPDATE OF f
            """,
            (slot_id,),
        ).fetchall()
        for fund_id, amount in refunds:
            connection.execute(
                "UPDATE sponsor_funds SET balance_cents = balance_cents + %s WHERE id = %s",
                (amount, fund_id),
            )


def render_dashboard(account, error=None, code=200, values=None):
    visible_slots, reservations = [], []
    calendar = None
    fund = None
    contributions = []
    language = "bg"
    filter_values = {}
    therapists = []
    appointment_groups = []
    selected_therapist = None
    review = None
    approved_delivery = "in_person"
    if account.role == "specialist":
        review = auth.latest_profile_review(account.id)
        if account.status == "active":
            visible_slots = get_specialist_slots(account.id)
            approved_delivery = auth.get_profile(account.id).get("delivery") or "in_person"
    elif account.role == "person":
        filters = read_slot_filters()
        today = datetime.now(UTC).date()
        month = browse_month(filters.day, today)
        visible_slots, reservations, counts = get_person_slots(account.id, filters, month)
        calendar = month_calendar(month, today, counts)
        filter_values = filters.model_dump(mode="json", exclude_none=True)
        therapists = get_therapists()
        ranks = {office["id"]: rank for rank, office in enumerate(therapists)}
        grouped_slots = {}
        for slot in visible_slots:
            grouped_slots.setdefault(slot["specialist_id"], []).append(slot)
        appointment_groups = sorted(
            grouped_slots.items(), key=lambda group: (ranks.get(group[0], len(ranks)), group[0])
        )
        selected_therapist = next((item for item in therapists if item["id"] == filters.specialist), None)
    elif account.role == "sponsor":
        fund = get_sponsor_totals(account.id)
        contributions = funding.recent_contributions(account.id) if fund else []
        language = funding.sponsor_language()
    return render_template(
        "slots.html",
        account=account,
        slots=visible_slots,
        reservations=reservations,
        booking_types=BOOKING_TYPES,
        publishable_kinds=PUBLISHABLE_KINDS,
        review=review,
        delivery_labels=auth.DELIVERY_LABELS,
        approved_delivery=approved_delivery,
        fund=fund,
        contributions=contributions,
        language=language,
        filter_values=filter_values,
        date_filters={key: value for key, value in filter_values.items() if key != "day"},
        calendar=calendar,
        therapists=therapists,
        appointment_groups=appointment_groups,
        selected_therapist=selected_therapist,
        now_utc=datetime.now(UTC),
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
        filters = read_slot_filters().model_dump(mode="json", exclude_none=True)
        return redirect(url_for("auth.login", **filters), code=303)
    if account.role == "admin":
        return redirect(url_for("admin.dashboard"), code=303)
    return render_dashboard(account)


@routes.get("/slots/history")
def reservation_history():
    account = auth.require_role("person")
    try:
        page = ReservationHistoryFields.model_validate(request.args.to_dict()).page
    except ValidationError:
        abort(400, "Изберете валидна страница от историята.")

    limit = RESERVATION_HISTORY_PAGE_SIZE
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        reservations = cursor.execute(
            PARTICIPANT_RESERVATIONS + """
                AND s.ends_at <= statement_timestamp()
                ORDER BY s.starts_at DESC, b.id DESC
                LIMIT %s OFFSET %s
            """,
            (account.id, limit + 1, (page - 1) * limit),
        ).fetchall()
    return render_template(
        "reservation_history.html", reservations=reservations[:limit], page=page, has_next=len(reservations) > limit,
        booking_types=BOOKING_TYPES, delivery_labels=auth.DELIVERY_LABELS, now_utc=datetime.now(UTC),
    )


@routes.get("/slots/calendar")
def calendar_month():
    account = auth.require_role("person")
    filters = read_slot_filters()
    today = datetime.now(UTC).date()
    month = browse_month(filters.day, today)
    with db.connect() as connection:
        counts = month_openings(connection, filters, month, has_first_session_voucher(connection, account.id))
    return render_template(
        "appointment_calendar_month.html",
        calendar=month_calendar(month, today, counts),
        filter_values=filters.model_dump(mode="json", exclude_none=True),
        date_filters=filters.model_dump(mode="json", exclude_none=True, exclude={"day"}),
    )


@routes.get("/sponsor")
def sponsor_dashboard():
    return render_dashboard(auth.require_role("sponsor"))


@routes.get("/sessions")
def session_choices():
    return render_template(
        "sessions.html",
        choices={kind: BOOKING_TYPES[kind] for kind in ("standard", "reduced")},
    )


def get_therapists(*, available_only=False, delivery=None, specialist_id=None):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            f"""
            SELECT a.id, a.display_name, p.city, p.office_address, p.office_directions, p.qualification,
                   COALESCE(p.delivery, 'in_person') AS delivery,
                   p.latitude::float8 AS latitude, p.longitude::float8 AS longitude
            FROM accounts AS a LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE a.role = 'specialist' AND a.status = 'active'
              AND ({localities.BURGAS_PROFILE})
              AND (%(specialist_id)s::bigint IS NULL OR a.id = %(specialist_id)s)
              AND (%(delivery)s::text IS NULL OR COALESCE(p.delivery, 'in_person') IN (%(delivery)s, 'both'))
              AND (NOT %(available_only)s OR EXISTS (
                  SELECT 1 FROM slots AS s
                  WHERE s.specialist_id = a.id AND {OPEN_SLOT} AND s.kind IN ('standard', 'reduced')
                    AND (%(delivery)s::text IS NULL OR s.delivery = %(delivery)s)
              ))
            ORDER BY a.display_name, p.city, a.id
            """,
            {"available_only": available_only, "delivery": delivery, "specialist_id": specialist_id},
        ).fetchall()


@routes.get("/therapists/<int:specialist_id>")
def specialist_profile(specialist_id):
    try:
        target = ReservationTarget(slot_id=specialist_id)
    except ValidationError:
        abort(404)
    profiles = get_therapists(specialist_id=target.slot_id)
    if not profiles:
        abort(404)
    return render_template("specialist_public.html", specialist=profiles[0], delivery_labels=auth.DELIVERY_LABELS)


@routes.get("/therapists")
def therapist_map():
    return render_specialist_directory(show_map=True)


@routes.get("/therapists/catalog")
def specialist_catalog():
    return render_specialist_directory(show_map=False)


def render_specialist_directory(*, show_map):
    try:
        filters = DirectoryFilters(
            available=request.args.get("available"),
            delivery=request.args.get("delivery") or None,
            profile=(request.args.get("profile") or "specialist") if show_map else "specialist",
        )
    except ValidationError:
        abort(400, "Проверете формата и вида на профила.")
    if filters.profile == "volunteer":
        with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            volunteers = cursor.execute(
                """
                SELECT a.display_name, v.expertise
                FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
                WHERE v.status = 'approved' AND v.listed AND a.role = 'person' AND a.status = 'active'
                ORDER BY a.display_name, a.id
                """
            ).fetchall()
        return render_template("therapist_map.html", profile=filters.profile, volunteers=volunteers)
    offices = get_therapists(available_only=filters.available == "1", delivery=filters.delivery)
    pins = [
        {
            "name": auth.specialist_display_name(office["display_name"], office["id"]),
            "address": office["office_address"],
            "directions": office.get("office_directions", ""),
            "point": [office["latitude"], office["longitude"]],
            "url": url_for("slots.specialist_profile", specialist_id=office["id"]),
        }
        for office in offices
        if office["office_address"] and office["latitude"] is not None and office["longitude"] is not None
    ] if show_map else []
    return render_template(
        "therapist_map.html", offices=offices, pins=pins, map_center=localities.BURGAS_CENTER, show_map=show_map,
        available=filters.available, delivery=filters.delivery, profile=filters.profile,
        delivery_labels=auth.DELIVERY_LABELS,
    )


@routes.post("/slots")
def publish():
    account = auth.require_role("specialist")
    values = request.form.to_dict()
    try:
        fields = SlotFields.model_validate(values)
    except ValidationError as error:
        if any(issue["loc"] == ("kind",) for issue in error.errors()):
            return render_dashboard(account, "Изберете валиден вид на часа.", 400, values)
        if any(issue["loc"] == ("delivery",) for issue in error.errors()):
            return render_dashboard(account, "Изберете валиден формат на часа.", 400, values)
        return render_dashboard(
            account, "Изберете бъдещо начало и край след началото.", 400, values
        )
    try:
        slot_id = create_slot(account.id, fields)
    except InvalidDelivery:
        return render_dashboard(account, "Изберете формат от одобрения ви профил.", 400, values)
    if slot_id is None:
        return render_dashboard(
            account, "Този интервал вече е зает или е започнал.", 409, values
        )
    flash("Часът е публикуван.", "success")
    return redirect(url_for("slots.dashboard"), code=303)


@routes.post("/slots/<int:slot_id>/cancel")
def cancel(slot_id):
    account = auth.require_role("specialist")
    try:
        target = ReservationTarget(slot_id=slot_id)
    except ValidationError:
        abort(404, "Този час не съществува.")
    try:
        CancellationFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Потвърдете, че искате да отмените часа.")
    cancel_slot(account.id, target.slot_id)
    flash("Часът е отменен.", "success")
    return redirect(url_for("slots.dashboard"), code=303)


@routes.post("/slots/<int:slot_id>/reserve")
def reserve(slot_id):
    auth.require_role("person")
    filters = read_slot_filters()
    try:
        target = ReservationTarget(slot_id=slot_id)
    except ValidationError:
        abort(404, "Този час не съществува.")
    return redirect(
        url_for("checkout.slot_page", slot_id=target.slot_id, **filters.model_dump(mode="json", exclude_none=True)),
        code=303,
    )
