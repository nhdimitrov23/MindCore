"""Participant checkout for vouchers, discounts and prepaid course sessions."""

from dataclasses import asdict, dataclass
from typing import Annotated, Literal
from uuid import UUID, uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
)
from itsdangerous import BadData, URLSafeTimedSerializer
from psycopg.rows import dict_row
from pydantic import (
    UUID4,
    BaseModel,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from backend import auth, course_support, db, localities, slots, support

routes = Blueprint("checkout", __name__)
VOUCHER_FEE = slots.PLATFORM_FEE_CENTS
VOUCHER_ONLY_KINDS = ("sponsored", "specialist_donated")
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
    fee: int = 0
    sponsor: int = 0
    promotion_id: int | None = None
    sessions: int | None = None
    credit_id: str | None = None

    @property
    def charge(self):
        return self.subtotal + self.fee


def available_courses(cursor):
    return cursor.execute(
        f"""
        SELECT c.*, a.display_name AS specialist FROM session_courses AS c
        JOIN accounts AS a ON a.id = c.specialist_id
        LEFT JOIN account_profiles AS p ON p.account_id = a.id
        WHERE a.role = 'specialist' AND a.status = 'active' AND ({localities.BURGAS_PROFILE})
        ORDER BY c.title, c.id
        """
    ).fetchall()


def credits(cursor, person_id, specialist_id=None):
    return cursor.execute(
        """
        SELECT o.id, c.title, a.display_name AS specialist, o.specialist_cents,
               CASE WHEN refund.order_id IS NULL THEN o.session_count - count(used.id) ELSE 0 END AS remaining,
               COALESCE(sum(used.specialist_cents), 0) AS paid_to_specialist,
               refund.unused_visits AS refunded_visits, refund.participant_cents AS refunded_cents
        FROM participant_orders AS o JOIN session_courses AS c ON c.id = o.course_id
        JOIN accounts AS a ON a.id = c.specialist_id
        LEFT JOIN course_refunds AS refund ON refund.order_id = o.id
        LEFT JOIN participant_orders AS used ON used.credit_order_id = o.id
            AND used.status = 'credited' AND used.released_at IS NULL
        WHERE o.person_id = %(person)s AND o.status = 'credited'
          AND (%(specialist)s::bigint IS NULL OR c.specialist_id = %(specialist)s)
        GROUP BY o.id, c.title, a.display_name, refund.order_id
        ORDER BY o.created_at, o.id
        """,
        {"person": person_id, "specialist": specialist_id},
    ).fetchall()


def target(cursor, mode, item_id):
    if mode == "slot":
        item = cursor.execute(
            f"""
            SELECT s.id, s.kind, s.delivery, s.starts_at, s.specialist_id, a.display_name AS specialist,
                   p.city, p.office_address, p.office_directions
            FROM slots AS s JOIN accounts AS a ON a.id = s.specialist_id
            LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE s.id = %s
              AND a.role = 'specialist' AND a.status = 'active' AND ({localities.BURGAS_PROFILE})
              AND s.cancelled_at IS NULL AND s.starts_at > clock_timestamp()
              AND NOT EXISTS (SELECT 1 FROM bookings WHERE slot_id = s.id)
            """,
            (item_id,),
        ).fetchone()
    else:
        item = cursor.execute(
            f"""
            SELECT c.*, a.display_name AS specialist FROM session_courses AS c
            JOIN accounts AS a ON a.id = c.specialist_id
            LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE c.id = %s AND a.role = 'specialist' AND a.status = 'active' AND ({localities.BURGAS_PROFILE})
            FOR SHARE OF a
            """,
            (item_id,),
        ).fetchone()
    if item is None:
        raise CheckoutUnavailable("Тази резервация или пакет вече не е наличен.")
    return item


def promotion(cursor, person_id, code, kind, scope, specialist_id, course_id=None):
    offer = cursor.execute(
        f"""
        SELECT p.* FROM checkout_promotions AS p
        WHERE p.code = %s AND p.person_id = %s AND p.kind = %s
          AND p.active_until > clock_timestamp() AND p.scope IN (%s, 'both')
          AND (p.specialist_id IS NULL OR p.specialist_id = %s)
          AND {course_support.OFFER_COURSE_AVAILABLE}
          AND NOT EXISTS (
              SELECT 1 FROM participant_support_requests AS r WHERE r.promotion_id = p.id
                AND r.course_id IS NOT NULL AND r.course_id IS DISTINCT FROM %s::bigint
          )
          AND NOT EXISTS (
              SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                AND o.status = 'credited' AND o.released_at IS NULL
          )
        """,
        (code, person_id, kind, scope, specialist_id, course_id),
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
        base, payout = support.course_prices(item)
        subtotal = payout
    else:
        count = None
        rates = slots.BOOKING_TYPES[item["kind"]]
        base = subtotal = 0 if item["kind"] in VOUCHER_ONLY_KINDS else rates.person_cents
        payout = rates.specialist_cents
        if selection.credit_id:
            available = credits(cursor, person_id, specialist_id) if item["kind"] == "standard" else []
            credit = next((row for row in available if row["id"] == selection.credit_id and row["remaining"]), None)
            if credit is None:
                raise CheckoutUnavailable("Този пакет няма свободни посещения за избрания час.")
            payout = (credit["specialist_cents"] - credit["paid_to_specialist"]) // credit["remaining"]
            return Price(base, 0, payout, credit_id=str(credit["id"]))
        if selection.voucher:
            offer = promotion(cursor, person_id, selection.voucher, "voucher", "session", specialist_id)
            if not support.can_book_first_session(cursor, person_id):
                raise CheckoutUnavailable("Ваучерът е само за първа резервация в Mind Core.")
            return Price(base, 0, payout, fee=VOUCHER_FEE, sponsor=payout, promotion_id=offer["id"])
        if item["kind"] in VOUCHER_ONLY_KINDS:
            raise CheckoutUnavailable("За този час е необходим ваучер за първа среща.")

    if not selection.discount:
        return Price(base, subtotal, payout, sessions=count)
    scope = "course" if count else "session"
    course_id = item["id"] if mode == "course" else None
    offer = promotion(cursor, person_id, selection.discount, "discount", scope, specialist_id, course_id)
    draw_limit = offer["draw_budget_cents"]
    if offer["support_budget_cents"] is not None:
        offered = max(0, subtotal - offer["support_budget_cents"])
    elif draw_limit is not None:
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


def render_courses(person, error=None, status=200, values=None):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        items = available_courses(cursor)
        balances = credits(cursor, person.id)
        offers = cursor.execute(
            f"""
            SELECT p.code, p.kind, p.scope, p.discount_percent, p.active_until, p.draw_budget_cents,
                   p.support_budget_cents, c.title AS supported_course, c.id AS supported_course_id,
                   p.active_until <= clock_timestamp() AS expired,
                   r.course_unavailable_at IS NOT NULL AS unavailable,
                   NOT ({slots.VOUCHER_STILL_ELIGIBLE_FOR_HOLD}) AS ineligible,
                   EXISTS (
                       SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                         AND o.status = 'credited' AND o.released_at IS NULL
                   ) AS used
            FROM checkout_promotions AS p
            LEFT JOIN participant_support_requests AS r ON r.promotion_id = p.id
            LEFT JOIN session_courses AS c ON c.id = r.course_id
            WHERE p.person_id = %s ORDER BY p.id DESC
            """,
            (person.id,),
        ).fetchall()
        support_request = cursor.execute(
            """
            SELECT r.status, c.title AS course_title, r.course_unavailable_at IS NOT NULL AS unavailable
            FROM participant_support_requests AS r LEFT JOIN session_courses AS c ON c.id = r.course_id
            WHERE r.person_id = %s ORDER BY r.id DESC LIMIT 1
            """,
            (person.id,),
        ).fetchone()
        first_visit = support.can_book_first_session(cursor, person.id) and not slots.has_first_session_voucher(
            connection, person.id
        )
        active_offer = support.has_active_offer(connection, person.id)
    return render_template(
        "participant_courses.html", courses=items, credits=balances, offers=offers,
        standard_cents=slots.BOOKING_TYPES["standard"].person_cents, voucher_fee=VOUCHER_FEE,
        support_request=support_request, first_visit=first_visit, active_offer=active_offer,
        error=error, values=values or {},
    ), status


@routes.get("/checkout/courses")
def courses():
    account = auth.current_account()
    if account and account.role == "person" and account.status == "active":
        return render_courses(account)
    return render_template(
        "financial_support.html", can_sign_in=account is None, voucher_fee=VOUCHER_FEE,
    )


@routes.post("/checkout/support")
def request_support():
    person = auth.require_role("person")
    values = request.form.to_dict()
    try:
        fields = support.RequestFields.model_validate(values)
    except ValidationError:
        return render_courses(person, "Изберете помощ и въведете бюджет в евро с до два знака след запетаята.", 400, values)
    try:
        with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            if not support.lock_participant(connection, person.id):
                abort(403)
            if support.has_active_offer(connection, person.id):
                raise CheckoutUnavailable("Вече имате активен код за подкрепа.")
            course_id = None if fields.option == "first_session" else fields.option
            if course_id is None:
                if slots.has_first_session_voucher(connection, person.id):
                    raise CheckoutUnavailable("Вече имате валиден ваучер за първа среща.")
                if not support.can_book_first_session(cursor, person.id):
                    raise CheckoutUnavailable("Ваучерът е само за първа резервация в Mind Core.")
                if fields.budget_cents < VOUCHER_FEE:
                    raise ValueError("С ваучер за първа среща ще дължите 1 €.")
                if fields.budget_cents >= slots.BOOKING_TYPES["standard"].person_cents:
                    raise ValueError("Посоченият бюджет покрива цената на стандартна среща.")
            else:
                course = target(cursor, "course", course_id)
                if fields.budget_cents >= support.course_prices(course)[1]:
                    raise ValueError("Посоченият бюджет покрива цената на избрания пакет.")
            row = cursor.execute(
                """
                INSERT INTO participant_support_requests (person_id, course_id, budget_cents)
                VALUES (%s, %s, %s)
                ON CONFLICT (person_id) WHERE status = 'pending' AND course_unavailable_at IS NULL
                DO NOTHING RETURNING id
                """,
                (person.id, course_id, fields.budget_cents),
            ).fetchone()
            if row is None:
                raise CheckoutUnavailable("Вече имате заявка за подкрепа, която очаква преглед.")
    except CheckoutUnavailable as failure:
        return render_courses(person, str(failure), 409, values)
    except ValueError as failure:
        return render_courses(person, str(failure), 400, values)
    return redirect(url_for(".courses", _anchor="support"), code=303)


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
        if mode == "slot" and item["kind"] == "specialist_donated" and not slots.has_first_session_voucher(connection, person.id):
            abort(404)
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
                    "location": slots.booking_location(
                        item["delivery"], item["city"], item["office_address"], item["office_directions"],
                    ) if mode == "slot" else None,
                })
    return render_template(
        "participant_checkout.html", mode=mode, item=item, price=price, quote=quote,
        credits=available, values=values, filters=filters, error=error,
        regular_cents=(
            (0 if item["kind"] in VOUCHER_ONLY_KINDS else slots.BOOKING_TYPES[item["kind"]].person_cents)
            if mode == "slot" else slots.BOOKING_TYPES["standard"].person_cents * item["session_count"]
        ),
        requires_voucher=mode == "slot" and item["kind"] in VOUCHER_ONLY_KINDS,
        voucher_fee=VOUCHER_FEE, delivery_labels=auth.DELIVERY_LABELS,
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
        if not support.lock_participant(connection, person.id):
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
                if mode == "slot" and "location" not in quote:
                    raise CheckoutUnavailable("Прегледът на часа е остарял. Отворете часа отново.")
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
                        promotion_id=price.promotion_id, expected_location=quote["location"],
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
        except slots.BookingLocationChanged:
            abort(409, "Адресът на кабинета се е променил. Отворете часа отново и проверете адреса.")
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
            SELECT o.*, c.title, s.starts_at, s.delivery, a.display_name AS specialist, p.kind AS promotion_kind,
                   b.office_city, b.office_address, b.office_directions,
                   refund.unused_visits AS refunded_visits, refund.participant_cents AS refunded_cents
            FROM participant_orders AS o LEFT JOIN slots AS s ON s.id = o.slot_id
            LEFT JOIN bookings AS b ON b.id = o.booking_id
            LEFT JOIN course_refunds AS refund ON refund.order_id = o.id
            LEFT JOIN session_courses AS c ON c.id = o.course_id
            LEFT JOIN checkout_promotions AS p ON p.id = o.promotion_id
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
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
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
        support_queue = cursor.execute(
            """
            SELECT r.id, r.budget_cents, r.submitted_at, a.email, c.title AS course_title,
                   c.session_count, c.discount_percent
            FROM participant_support_requests AS r JOIN accounts AS a ON a.id = r.person_id
            LEFT JOIN session_courses AS c ON c.id = r.course_id
            WHERE r.status = 'pending' AND r.course_unavailable_at IS NULL
              AND a.role = 'person' AND a.status = 'active'
            ORDER BY r.submitted_at, r.id
            """
        ).fetchall()
        funding_budget = support.funding_budget(connection)
        for item in support_queue:
            item["required_cents"] = (
                max(0, support.course_prices(item)[1] - item["budget_cents"])
                if item["course_title"] else slots.BOOKING_TYPES["standard"].specialist_cents
            )
    return render_template(
        "checkout_admin.html", specialists=specialists, offers=offers, courses=course_list, error=error,
        support_queue=support_queue, funding_budget=funding_budget,
    ), status


@routes.get("/admin/checkout")
def admin_offers():
    auth.require_role("admin")
    return render_admin_offers()


@routes.post("/admin/checkout/support/<int:request_id>/review")
def review_support(request_id):
    admin = auth.require_role("admin")
    try:
        fields = support.ReviewFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Изберете решение за заявката.")
    if not 1 <= request_id <= 2**63 - 1:
        abort(404)

    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        requester = connection.execute(
            "SELECT person_id, course_id FROM participant_support_requests WHERE id = %s", (request_id,)
        ).fetchone()
        if requester is None:
            abort(404)
        person_id, course_id = requester
        if not support.lock_participant(connection, person_id):
            abort(409, "Профилът на участника вече е неактивен.")
        course = None
        if fields.decision == "approve" and course_id is not None:
            # Removal locks the specialist before retiring the request. Use the same order.
            try:
                course = target(cursor, "course", course_id)
            except CheckoutUnavailable as failure:
                abort(409, str(failure))
        pending = cursor.execute(
            """
            SELECT * FROM participant_support_requests
            WHERE id = %s AND status = 'pending' AND course_unavailable_at IS NULL FOR UPDATE
            """,
            (request_id,),
        ).fetchone()
        if pending is None:
            abort(409, "Заявката вече е разгледана.")

        promotion_id = None
        if fields.decision == "approve":
            try:
                if support.has_active_offer(connection, person_id):
                    raise CheckoutUnavailable("Участникът вече има активен код за подкрепа.")
                if course is not None:
                    if pending["budget_cents"] >= support.course_prices(course)[1]:
                        raise CheckoutUnavailable("Посоченият бюджет покрива текущата цена на пакета.")
                elif slots.has_first_session_voucher(connection, person_id):
                    raise CheckoutUnavailable("Участникът вече има валиден ваучер за първа среща.")
                elif not support.can_book_first_session(cursor, person_id):
                    raise CheckoutUnavailable("Участникът вече има резервация.")
                promotion_id = support.issue(cursor, person_id, course, pending["budget_cents"])
            except CheckoutUnavailable as failure:
                abort(409, str(failure))
            except slots.InsufficientFunds:
                abort(409, "Свободните средства във фонда не стигат. Заявката остава за преглед.")
        cursor.execute(
            """
            UPDATE participant_support_requests
            SET status = %s, reviewed_at = clock_timestamp(), reviewed_by = %s, promotion_id = %s
            WHERE id = %s
            """,
            ("approved" if promotion_id else "declined", admin.id, promotion_id, request_id),
        )
    return redirect(url_for(".admin_offers", _anchor="support-queue"), code=303)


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
