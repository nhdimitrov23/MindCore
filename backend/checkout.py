"""Participant checkout for vouchers, discounts and prepaid course sessions."""

from dataclasses import asdict, dataclass
from typing import Annotated, Literal
from uuid import UUID, uuid4

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from psycopg.rows import dict_row
from pydantic import UUID4, BaseModel, Field, StringConstraints, ValidationError, field_validator, model_validator

from backend import auth, db, offer_draw, slots

routes = Blueprint("checkout", __name__)
PLATFORM_FEE = slots.PLATFORM_FEE_CENTS
Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{3,31}$")]
PositiveId = Annotated[int, Field(ge=1, le=2**63 - 1)]


class CheckoutUnavailable(ValueError):
    """The selection cannot currently be purchased."""


class Selection(BaseModel):
    voucher: Code | None = None
    discount: Code | None = None
    credit_id: UUID4 | None = None

    @field_validator("voucher", "discount", mode="before")
    @classmethod
    def normalize_code(cls, value):
        if isinstance(value, str):
            return value.strip().upper() or None
        return value

    @field_validator("credit_id", mode="before")
    @classmethod
    def empty_credit(cls, value):
        return None if value == "" else value

    @model_validator(mode="after")
    def one_benefit(self):
        if sum(value is not None for value in (self.voucher, self.discount, self.credit_id)) > 1:
            raise ValueError("Choose one benefit.")
        return self


class Confirmation(BaseModel):
    quote: Annotated[str, StringConstraints(min_length=1, max_length=3000)]
    outcome: Literal["credited", "declined", "cancelled", "use_credit"]


class PromotionFields(BaseModel):
    code: Code
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254)]
    kind: Literal["voucher", "discount"]
    scope: Literal["session", "course", "both"] = "both"
    discount_percent: int = Field(default=25, ge=1, le=99)
    valid_days: int = Field(default=30, ge=1, le=365)
    payer: Literal["sponsor", "specialist"] = "sponsor"
    specialist_id: PositiveId | None = None

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("specialist_id", mode="before")
    @classmethod
    def empty_specialist(cls, value):
        return None if value == "" else value

    @model_validator(mode="after")
    def specialist_discount(self):
        if self.kind == "discount" and self.payer == "specialist" and self.specialist_id is None:
            raise ValueError("Select a specialist for this discount.")
        return self


class CourseFields(BaseModel):
    specialist_id: PositiveId
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    session_count: int = Field(ge=2, le=24)
    discount_percent: int = Field(ge=1, le=99)


@dataclass(frozen=True)
class Price:
    base: int
    subtotal: int
    payout: int
    fee: int = PLATFORM_FEE
    sponsor: int = 0
    promotion_id: int | None = None
    sessions: int | None = None
    credit_id: str | None = None

    @property
    def charge(self):
        return self.subtotal + self.fee


def available_courses(cursor):
    return cursor.execute(
        """
        SELECT c.*, a.display_name AS specialist FROM session_courses AS c
        JOIN accounts AS a ON a.id = c.specialist_id
        WHERE a.role = 'specialist' AND a.status = 'active'
        ORDER BY c.title, c.id
        """
    ).fetchall()


def credits(cursor, person_id, specialist_id=None):
    return cursor.execute(
        """
        SELECT o.id, c.title, a.display_name AS specialist, o.specialist_cents,
               o.session_count - count(used.id) AS remaining,
               COALESCE(sum(used.specialist_cents), 0) AS paid_to_specialist
        FROM participant_orders AS o JOIN session_courses AS c ON c.id = o.course_id
        JOIN accounts AS a ON a.id = c.specialist_id
        LEFT JOIN participant_orders AS used ON used.credit_order_id = o.id
            AND used.status = 'credited' AND used.released_at IS NULL
        WHERE o.person_id = %(person)s AND o.status = 'credited'
          AND (%(specialist)s::bigint IS NULL OR c.specialist_id = %(specialist)s)
        GROUP BY o.id, c.title, a.display_name
        ORDER BY o.created_at, o.id
        """,
        {"person": person_id, "specialist": specialist_id},
    ).fetchall()


def target(cursor, mode, item_id):
    if mode == "slot":
        item = cursor.execute(
            """
            SELECT s.id, s.kind, s.delivery, s.starts_at, s.specialist_id, a.display_name AS specialist,
                   p.city, p.office_address, p.office_directions
            FROM slots AS s JOIN accounts AS a ON a.id = s.specialist_id
            LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE s.id = %s AND s.kind <> 'specialist_donated'
              AND a.role = 'specialist' AND a.status = 'active'
              AND s.cancelled_at IS NULL AND s.starts_at > clock_timestamp()
              AND NOT EXISTS (SELECT 1 FROM bookings WHERE slot_id = s.id)
            """,
            (item_id,),
        ).fetchone()
    else:
        item = cursor.execute(
            """
            SELECT c.*, a.display_name AS specialist FROM session_courses AS c
            JOIN accounts AS a ON a.id = c.specialist_id
            WHERE c.id = %s AND a.role = 'specialist' AND a.status = 'active'
            FOR SHARE OF a
            """,
            (item_id,),
        ).fetchone()
    if item is None:
        raise CheckoutUnavailable("Тази резервация или пакет вече не е наличен.")
    return item


def promotion(cursor, person_id, code, kind, scope, specialist_id):
    offer = cursor.execute(
        """
        SELECT p.* FROM checkout_promotions AS p
        WHERE p.code = %s AND p.person_id = %s AND p.kind = %s
          AND p.active_until > clock_timestamp() AND p.scope IN (%s, 'both')
          AND (p.specialist_id IS NULL OR p.specialist_id = %s)
          AND NOT EXISTS (
              SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                AND o.status = 'credited' AND o.released_at IS NULL
          )
        """,
        (code, person_id, kind, scope, specialist_id),
    ).fetchone()
    if offer is None:
        raise CheckoutUnavailable("Този код не е валиден за профила, часа или пакета.")
    return offer


def calculate_price(cursor, person_id, mode, item, selection):
    specialist_id = item["specialist_id"]
    if mode == "course":
        if selection.credit_id or selection.voucher:
            raise CheckoutUnavailable("За пакет можете да използвате само код за отстъпка.")
        count = item["session_count"]
        base = slots.BOOKING_TYPES["standard"].person_cents * count
        subtotal = payout = base - base * item["discount_percent"] // 100
    else:
        count = None
        rates = slots.BOOKING_TYPES[item["kind"]]
        base = subtotal = 0 if item["kind"] == "sponsored" else rates.person_cents
        payout = rates.specialist_cents
        if selection.credit_id:
            available = credits(cursor, person_id, specialist_id) if item["kind"] == "standard" else []
            credit = next((row for row in available if row["id"] == selection.credit_id and row["remaining"]), None)
            if credit is None:
                raise CheckoutUnavailable("Този пакет няма свободни посещения за избрания час.")
            payout = (credit["specialist_cents"] - credit["paid_to_specialist"]) // credit["remaining"]
            return Price(base, 0, payout, fee=0, credit_id=str(credit["id"]))
        if selection.voucher:
            offer = promotion(cursor, person_id, selection.voucher, "voucher", "session", specialist_id)
            earlier = cursor.execute(
                """
                SELECT 1 FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
                WHERE b.person_id = %s AND s.cancelled_at IS NULL LIMIT 1
                """,
                (person_id,),
            ).fetchone()
            if earlier:
                raise CheckoutUnavailable("Ваучерът е само за първа резервация в Dead Air.")
            return Price(base, 0, payout, sponsor=payout, promotion_id=offer["id"])
        if item["kind"] == "sponsored":
            raise CheckoutUnavailable("За този финансиран час е необходим ваучер за първа среща.")

    if not selection.discount:
        return Price(base, subtotal, payout, sessions=count)
    scope = "course" if count else "session"
    offer = promotion(cursor, person_id, selection.discount, "discount", scope, specialist_id)
    draw_limit = offer["draw_budget_cents"]
    if draw_limit is not None:
        discount = min(draw_limit, subtotal * offer["discount_percent"] // 100)
        offered = subtotal - discount
    else:
        offered = base - base * offer["discount_percent"] // 100
    if offered >= subtotal:
        return Price(base, subtotal, payout, sessions=count)
    subsidy = subtotal - offered
    if offer["payer"] == "sponsor":
        return Price(base, offered, payout, sponsor=subsidy, promotion_id=offer["id"], sessions=count)
    return Price(base, offered, payout - subsidy, promotion_id=offer["id"], sessions=count)


def signer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="participant-checkout-v2")


@routes.get("/checkout/courses")
def courses():
    person = auth.require_role("person")
    week = offer_draw.current_week()
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        items = available_courses(cursor)
        balances = credits(cursor, person.id)
        offers = cursor.execute(
            """
            SELECT p.code, p.kind, p.scope, p.discount_percent, p.active_until, p.draw_budget_cents,
                   p.active_until <= clock_timestamp() AS expired,
                   EXISTS (
                       SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                         AND o.status = 'credited' AND o.released_at IS NULL
                   ) AS used
            FROM checkout_promotions AS p WHERE p.person_id = %s ORDER BY p.id DESC
            """,
            (person.id,),
        ).fetchall()
        entries = cursor.execute(
            """
            SELECT d.week_start, d.completed_at, p.kind AS won
            FROM funding_draw_entries AS e JOIN funding_draws AS d ON d.week_start = e.week_start
            LEFT JOIN checkout_promotions AS p ON p.draw_week = d.week_start AND p.person_id = e.person_id
            WHERE e.person_id = %s ORDER BY d.week_start DESC LIMIT 2
            """,
            (person.id,),
        ).fetchall()
    return render_template(
        "participant_courses.html", courses=items, credits=balances, offers=offers,
        standard_cents=slots.BOOKING_TYPES["standard"].person_cents, platform_fee=PLATFORM_FEE,
        joined=any(entry["week_start"] == week for entry in entries),
        past_entry=next((entry for entry in entries if entry["week_start"] < week), None),
        draw_percent=offer_draw.DISCOUNT_PERCENT, draw_limit=offer_draw.DISCOUNT_MAX_CENTS,
    )


@routes.post("/checkout/draw")
def draw():
    person = auth.require_role("person")
    action = request.form.get("action")
    if action not in ("join", "check"):
        abort(400, "Изберете действие за жребия.")
    week = offer_draw.current_week()
    with db.connect() as connection:
        offer_draw.resolve_draws(connection, week)
        if action == "join":
            active = connection.execute(
                "SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active' FOR SHARE",
                (person.id,),
            ).fetchone()
            if not active:
                abort(403)
            if not offer_draw.enter_week(connection, person.id, week):
                abort(409, "Седмицата приключи. Презаредете страницата и се включете за следващия жребий.")
    return redirect(url_for(".courses", _anchor="draw"), code=303)


def open_checkout(mode, item_id):
    person = auth.require_role("person")
    if not 1 <= item_id <= 2**63 - 1:
        abort(404)
    filters = slots.read_slot_filters().model_dump(mode="json", exclude_none=True) if mode == "slot" else {}
    error = None
    price = None
    quote = None
    status = 200
    values = request.form.to_dict()
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        try:
            item = target(cursor, mode, item_id)
        except CheckoutUnavailable as failure:
            abort(409, str(failure))
        available = credits(cursor, person.id, item["specialist_id"]) if (
            mode == "slot" and item["kind"] == "standard"
        ) else []
        if request.method == "POST":
            try:
                selection = Selection.model_validate(values)
                price = calculate_price(cursor, person.id, mode, item, selection)
            except ValidationError:
                error, status = "Въведете един валиден ваучер, код или пакет.", 400
            except CheckoutUnavailable as failure:
                error, status = str(failure), 409
            else:
                quote = signer().dumps({
                    "order": str(uuid4()), "person": person.id, "mode": mode,
                    "item": item_id, "selection": selection.model_dump(mode="json"),
                    "price": asdict(price), "filters": filters,
                })
    return render_template(
        "participant_checkout.html", mode=mode, item=item, price=price, quote=quote,
        credits=available, values=values, filters=filters, error=error,
        regular_cents=(
            (0 if item["kind"] == "sponsored" else slots.BOOKING_TYPES[item["kind"]].person_cents)
            if mode == "slot" else slots.BOOKING_TYPES["standard"].person_cents * item["session_count"]
        ),
        platform_fee=PLATFORM_FEE, delivery_labels=auth.DELIVERY_LABELS,
    ), status


@routes.route("/checkout/slots/<int:slot_id>", methods=["GET", "POST"])
def slot_page(slot_id):
    return open_checkout("slot", slot_id)


@routes.route("/checkout/courses/<int:course_id>", methods=["GET", "POST"])
def course_page(course_id):
    return open_checkout("course", course_id)


@routes.post("/checkout/confirm")
def confirm():
    person = auth.require_role("person")
    try:
        fields = Confirmation.model_validate(request.form.to_dict())
        quote = signer().loads(fields.quote, max_age=15 * 60)
    except (ValidationError, BadData):
        abort(400, "Прегледът на плащането е изтекъл. Започнете отново.")
    if quote["person"] != person.id:
        abort(404)

    order_id = UUID(quote["order"])
    mode, item_id = quote["mode"], quote["item"]
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (person.id,))
        active = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active' FOR SHARE",
            (person.id,),
        ).fetchone()
        if not active:
            abort(403)
        existing = connection.execute(
            "SELECT id FROM participant_orders WHERE id = %s AND person_id = %s", (order_id, person.id)
        ).fetchone()
        if existing:
            return redirect(url_for(".receipt", order_id=order_id, **quote["filters"]), code=303)

        price = Price(**quote["price"])
        state = "credited" if fields.outcome == "use_credit" else fields.outcome
        booking_id = None
        try:
            item = target(cursor, mode, item_id)
            if state == "credited":
                selection = Selection.model_validate(quote["selection"])
                actual = calculate_price(cursor, person.id, mode, item, selection)
                if actual != price:
                    raise CheckoutUnavailable("Цената или кодът вече не е наличен. Прегледайте резервацията отново.")
                if bool(price.credit_id) != (fields.outcome == "use_credit"):
                    abort(400, "Изберете правилния начин за потвърждаване на резервацията.")
                if mode == "slot":
                    booking_id = slots.reserve_in_transaction(
                        connection, person.id, item_id,
                        lambda kind: slots.Rates(slots.BOOKING_TYPES[kind].label, price.charge, price.payout, price.sponsor),
                        promotion_id=price.promotion_id,
                    )
                    if booking_id is None:
                        raise CheckoutUnavailable("Този час вече не е наличен или се застъпва с ваша резервация.")
            connection.execute(
                """
                INSERT INTO participant_orders (
                    id, person_id, slot_id, course_id, credit_order_id, promotion_id,
                    booking_id, status, charge_cents, platform_fee_cents, specialist_cents, session_count
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (order_id, person.id, item_id if mode == "slot" else None, item_id if mode == "course" else None,
                 price.credit_id, price.promotion_id, booking_id, state, price.charge, price.fee,
                 price.payout, price.sessions),
            )
            if mode == "course" and state == "credited" and price.sponsor:
                slots.debit_sponsor_funds(
                    connection, None, price.sponsor, course_order_id=order_id, promotion_id=price.promotion_id
                )
        except slots.InsufficientFunds:
            abort(409, "Няма достатъчно средства във фонда за тази отстъпка или ваучер.")
        except CheckoutUnavailable as failure:
            abort(409, str(failure))

    return redirect(url_for(".receipt", order_id=order_id, **quote["filters"]), code=303)


@routes.get("/checkout/receipt/<uuid:order_id>")
def receipt(order_id):
    person = auth.require_role("person")
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        order = cursor.execute(
            """
            SELECT o.*, c.title, s.starts_at, a.display_name AS specialist
            FROM participant_orders AS o LEFT JOIN slots AS s ON s.id = o.slot_id
            LEFT JOIN session_courses AS c ON c.id = o.course_id
            JOIN accounts AS a ON a.id = COALESCE(s.specialist_id, c.specialist_id)
            WHERE o.id = %s AND o.person_id = %s
            """,
            (order_id, person.id),
        ).fetchone()
    if order is None:
        abort(404)
    filters = slots.read_slot_filters().model_dump(mode="json", exclude_none=True) if order["slot_id"] else {}
    return render_template("participant_receipt.html", order=order, filters=filters)


def render_admin_offers(error=None, status=200):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        specialists = cursor.execute(
            "SELECT id, display_name FROM accounts WHERE role = 'specialist' AND status = 'active' ORDER BY display_name"
        ).fetchall()
        offers = cursor.execute(
            """
            SELECT p.*, a.email FROM checkout_promotions AS p JOIN accounts AS a ON a.id = p.person_id
            ORDER BY p.id DESC LIMIT 30
            """
        ).fetchall()
        course_list = available_courses(cursor)
    return render_template(
        "checkout_admin.html", specialists=specialists, offers=offers, courses=course_list, error=error,
    ), status


@routes.get("/admin/checkout")
def admin_offers():
    auth.require_role("admin")
    return render_admin_offers()


@routes.post("/admin/checkout/promotions")
def issue_promotion():
    auth.require_role("admin")
    try:
        fields = PromotionFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_admin_offers("Проверете кода, имейла, срока и специалиста за отстъпката.", 400)

    voucher = fields.kind == "voucher"
    specialist_id = None if voucher else fields.specialist_id
    with db.connect() as connection:
        row = connection.execute(
            """
            INSERT INTO checkout_promotions (
                code, person_id, kind, scope, discount_percent, payer, specialist_id, active_until
            )
            SELECT %s, p.id, %s, %s, %s, %s, %s, clock_timestamp() + make_interval(days => %s)
            FROM accounts AS p WHERE p.email = %s AND p.role = 'person' AND p.status = 'active'
              AND (%s::bigint IS NULL OR EXISTS (
                  SELECT 1 FROM accounts AS a WHERE a.id = %s AND a.role = 'specialist' AND a.status = 'active'
              ))
            ON CONFLICT (code) DO NOTHING RETURNING id
            """,
            (fields.code, fields.kind, "session" if voucher else fields.scope, 100 if voucher else fields.discount_percent,
             "sponsor" if voucher else fields.payer, specialist_id, fields.valid_days, fields.email,
             specialist_id, specialist_id),
        ).fetchone()
    if row is None:
        return render_admin_offers("Няма активен участник или специалист, или кодът вече съществува.", 409)
    return redirect(url_for(".admin_offers"), code=303)


@routes.post("/admin/checkout/courses")
def publish_course():
    auth.require_role("admin")
    try:
        fields = CourseFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_admin_offers("Въведете специалист, име, брой посещения и процент за пакета.", 400)
    with db.connect() as connection:
        row = connection.execute(
            """
            INSERT INTO session_courses (specialist_id, title, session_count, discount_percent)
            SELECT id, %s, %s, %s FROM accounts
            WHERE id = %s AND role = 'specialist' AND status = 'active'
            ON CONFLICT (specialist_id, title) DO NOTHING RETURNING id
            """,
            (fields.title, fields.session_count, fields.discount_percent, fields.specialist_id),
        ).fetchone()
    if row is None:
        return render_admin_offers("Специалистът не е активен или вече има пакет с това име.", 409)
    return redirect(url_for(".admin_offers"), code=303)
