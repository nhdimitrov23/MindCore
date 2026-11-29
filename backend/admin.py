"""Admin-only account review, appointment overview and simulated sponsor budgets."""

from decimal import Decimal
from typing import Annotated, Literal

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from psycopg.rows import dict_row
from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from backend import auth, course_refunds, course_support, db, slots, support
from backend.funding import MAX_BALANCE_CENTS, PARTNERSHIP_INTERESTS, AmountFields
from backend.slots import BOOKING_TYPES

routes = Blueprint("admin", __name__, url_prefix="/admin")
ROLE_LABELS = {
    "person": "Участник",
    "specialist": "Специалист",
    "sponsor": "Спонсор",
    "admin": "Администратор",
}
STATUS_LABELS = {"active": "Активен", "pending": "В изчакване", "disabled": "Деактивиран"}


class AccountTarget(BaseModel):
    id: int = Field(ge=1, le=2**63 - 1)


class ReviewFields(BaseModel):
    decision: Literal["approve", "reject"]


class RemovalFields(BaseModel):
    confirmed: Literal["yes"]
    refund_courses: Literal["yes"] | None = None
    expected_unused_visits: int | None = Field(default=None, ge=1)


class CourseRefundFields(BaseModel):
    confirmed: Literal["yes"]
    expected_unused_visits: int = Field(ge=1)


class SponsorFields(auth.LoginFields, AmountFields):
    display_name: Annotated[
        str, StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=auth.PROFILE_TEXT_PATTERN
        ),
    ]
    password: str = Field(min_length=12, max_length=1024)


class BudgetFields(AmountFields):
    direction: Literal["add", "subtract"]
    reason: Annotated[
        str, StringConstraints(
            strip_whitespace=True, min_length=1, max_length=300, pattern=auth.PROFILE_TEXT_PATTERN
        ),
    ]

    @field_validator("amount")
    @classmethod
    def amount_is_positive(cls, amount):
        if Decimal(amount.replace(",", ".")) == 0:
            raise ValueError("Adjustment must be positive.")
        return amount

    @property
    def delta_cents(self):
        return self.amount_cents if self.direction == "add" else -self.amount_cents


@routes.before_request
def protect_admin():
    g.admin = auth.require_role("admin")


def target_id(value):
    try:
        return AccountTarget(id=value).id
    except ValidationError:
        abort(404)


def render_dashboard(error=None, status=200):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        upcoming = cursor.execute(
            """
            SELECT b.id, s.starts_at, s.ends_at, s.kind, a.display_name AS specialist
            FROM bookings AS b
            JOIN slots AS s ON s.id = b.slot_id
            JOIN accounts AS a ON a.id = s.specialist_id
            WHERE s.starts_at > now() AND s.cancelled_at IS NULL
            ORDER BY s.starts_at, b.id
            """
        ).fetchall()
        specialists = cursor.execute(
            """
            SELECT a.id, a.email, a.status, r.id AS review_id, r.details, r.submitted_at
            FROM specialist_profile_reviews AS r JOIN accounts AS a ON a.id = r.account_id
            WHERE a.role = 'specialist' AND a.status <> 'disabled' AND r.status = 'pending'
            ORDER BY r.submitted_at, r.id
            """
        ).fetchall()
        volunteers = cursor.execute(
            """
            SELECT v.id, v.university, v.study_year, v.full_name, v.expertise, v.background, v.availability,
                   v.created_at, a.email, a.display_name
            FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
            WHERE v.status = 'pending' AND a.status = 'active'
            ORDER BY v.created_at, v.id
            """
        ).fetchall()
        accounts = cursor.execute(
            """
            SELECT a.id, a.email, a.display_name, a.role, a.status,
                   COALESCE(credits.unused_visits, 0) AS unused_visits
            FROM accounts AS a
            LEFT JOIN (
                SELECT owner.account_id, sum(c.unused_visits) AS unused_visits
                FROM unused_course_orders AS c
                CROSS JOIN LATERAL (VALUES (c.person_id), (c.specialist_id)) AS owner(account_id)
                GROUP BY owner.account_id
            ) AS credits ON credits.account_id = a.id
            ORDER BY a.role, a.email
            """
        ).fetchall()
        sponsors = cursor.execute(
            """
            SELECT a.id, a.display_name, a.status, f.balance_cents
            FROM sponsor_funds AS f JOIN accounts AS a ON a.id = f.sponsor_id
            WHERE a.role = 'sponsor'
            ORDER BY a.display_name, a.id
            """
        ).fetchall()
        inquiry_rows = cursor.execute(
            """
            SELECT id, name, email, organization, interest, created_at
            FROM partnership_inquiries WHERE handled_at IS NULL
            ORDER BY created_at, id LIMIT 50
            """,
        ).fetchall()
        funding_budget = support.funding_budget(connection)
        common_fund = cursor.execute(
            """
            SELECT COALESCE((SELECT sum(c.amount_cents) FROM sponsor_contributions AS c
                       WHERE c.fund_id = f.id AND c.status = 'credited'), 0) AS received_cents,
                   COALESCE((SELECT sum(e.amount_cents) FROM funding_entries AS e
                       JOIN bookings AS b ON b.id = e.booking_id JOIN slots AS s ON s.id = b.slot_id
                       WHERE e.fund_id = f.id AND s.cancelled_at IS NULL), 0) AS session_cents,
                   COALESCE((SELECT sum(e.amount_cents) FROM net_course_funding_entries AS e
                       WHERE e.fund_id = f.id), 0) AS course_cents
            FROM sponsor_funds AS f WHERE f.sponsor_id IS NULL
            """,
        ).fetchone()
        funding_activity = cursor.execute(
            """
            WITH activity AS (
                SELECT c.fund_id, c.status, c.amount_cents,
                       COALESCE(c.resolved_at, c.created_at) AS occurred_at,
                       NULL::timestamptz AS appointment_at, NULL::bigint AS adjustment_id
                FROM sponsor_contributions AS c
                UNION ALL
                SELECT e.fund_id, movement.status, movement.amount_cents, movement.occurred_at, s.starts_at, NULL
                FROM funding_entries AS e
                JOIN bookings AS b ON b.id = e.booking_id
                JOIN slots AS s ON s.id = b.slot_id
                CROSS JOIN LATERAL (VALUES
                    (b.created_at, 'reserved', -e.amount_cents),
                    (s.cancelled_at, 'refunded', e.amount_cents)
                ) AS movement (occurred_at, status, amount_cents)
                WHERE movement.occurred_at IS NOT NULL
                UNION ALL
                SELECT e.fund_id, 'course', -e.amount_cents, o.created_at, NULL, NULL
                FROM course_funding_entries AS e
                JOIN participant_orders AS o ON o.id = e.order_id
                UNION ALL
                SELECT e.fund_id, 'refunded', e.amount_cents, r.refunded_at, NULL, NULL
                FROM course_funding_refunds AS e JOIN course_refunds AS r ON r.order_id = e.order_id
                UNION ALL
                SELECT j.fund_id, 'adjusted', j.delta_cents, j.created_at, NULL, j.id
                FROM sponsor_budget_adjustments AS j
            )
            SELECT activity.status, activity.amount_cents, activity.occurred_at, activity.appointment_at,
                   COALESCE(a.display_name, 'Общ фонд') AS sponsor, f.sponsor_id IS NULL AS is_common_fund,
                   occurred_at AT TIME ZONE 'Europe/Sofia' AS occurred_local,
                   appointment_at AT TIME ZONE 'Europe/Sofia' AS appointment_local,
                   adjustment.reason, adjustment.balance_after_cents, actor.display_name AS admin_name
            FROM activity
            JOIN sponsor_funds AS f ON f.id = activity.fund_id
            LEFT JOIN accounts AS a ON a.id = f.sponsor_id
            LEFT JOIN sponsor_budget_adjustments AS adjustment ON adjustment.id = activity.adjustment_id
            LEFT JOIN accounts AS actor ON actor.id = adjustment.admin_id
            ORDER BY occurred_at DESC, sponsor, activity.status, amount_cents, adjustment.id DESC
            LIMIT 40
            """
        ).fetchall()
    return render_template(
        "admin.html",
        upcoming=upcoming,
        specialists=specialists,
        volunteers=volunteers,
        accounts=accounts,
        sponsors=sponsors,
        funding_activity=funding_activity,
        common_fund=common_fund,
        partnership_inquiries=inquiry_rows,
        partnership_interests=PARTNERSHIP_INTERESTS,
        volunteer_availability=auth.VOLUNTEER_AVAILABILITY,
        funding_budget=funding_budget,
        booking_types=BOOKING_TYPES,
        role_labels=ROLE_LABELS,
        delivery_labels=auth.DELIVERY_LABELS,
        status_labels=STATUS_LABELS,
        error=error,
    ), status


def success(message):
    flash(message, "admin_success")
    return redirect(url_for("admin.dashboard"), code=303)


def review_decision():
    try:
        return ReviewFields.model_validate(request.form.to_dict()).decision
    except ValidationError:
        abort(400, "Изберете дали да одобрите или отхвърлите заявлението.")


@routes.get("")
def dashboard():
    return render_dashboard()


@routes.post("/partnerships/<int:inquiry_id>/resolve")
def resolve_partnership(inquiry_id):
    inquiry_id = target_id(inquiry_id)
    with db.connect() as connection:
        updated = connection.execute(
            """
            UPDATE partnership_inquiries SET handled_at = now()
            WHERE id = %s AND handled_at IS NULL RETURNING id
            """,
            (inquiry_id,),
        ).fetchone()
    if updated is None:
        abort(404)
    return success("Запитването е отбелязано като обработено.")


@routes.post("/specialists/<int:account_id>/review")
def review_specialist(account_id):
    account_id = target_id(account_id)
    approved = review_decision() == "approve"
    review_id = request.form.get("review_id")
    if review_id is None:
        abort(409, "Специалистът трябва да изпрати профил за преглед.")
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        candidate = cursor.execute(
            """
            SELECT id FROM accounts
            WHERE id = %s AND role = 'specialist' AND status <> 'disabled'
            FOR NO KEY UPDATE
            """,
            (account_id,),
        ).fetchone()
        if candidate is None:
            abort(409, "Заявлението вече е разгледано или профилът е премахнат.")
        review = cursor.execute(
            """
            SELECT id, details FROM specialist_profile_reviews
            WHERE id = %s AND account_id = %s AND status = 'pending'
            """,
            (target_id(review_id), account_id),
        ).fetchone()
        if not review:
            abort(409, "Заявката е заменена или вече е разгледана. Презаредете панела.")
        if approved:
            try:
                fields = auth.SpecialistProfileFields.model_validate(review["details"])
            except ValidationError:
                abort(409, "Данните в заявката са непълни. Специалистът може да изпрати нова заявка.")
            if fields.delivery != "both" and connection.execute(
                """
                SELECT 1 FROM slots WHERE specialist_id = %s AND delivery <> %s
                AND ends_at > clock_timestamp() AND cancelled_at IS NULL LIMIT 1
                """,
                (account_id, fields.delivery),
            ).fetchone():
                abort(409, "Преди одобрение трябва да приключат или да се отменят часовете в отпадащия формат.")
            auth.apply_public_profile(connection, account_id, fields)
            connection.execute("UPDATE accounts SET status = 'active' WHERE id = %s", (account_id,))
        connection.execute(
            """
            UPDATE specialist_profile_reviews SET status = %s, reviewer_id = %s, reviewed_at = clock_timestamp()
            WHERE id = %s
            """,
            ("approved" if approved else "rejected", g.admin.id, review["id"]),
        )
    return success("Специалистът е одобрен." if approved else "Заявлението на специалиста е отхвърлено.")


@routes.post("/volunteers/<int:application_id>/review")
def review_volunteer(application_id):
    application_id = target_id(application_id)
    approved = review_decision() == "approve"
    with db.connect() as connection:
        applicant = connection.execute(
            """
            SELECT a.id FROM accounts AS a JOIN volunteer_applications AS v ON v.account_id = a.id
            WHERE v.id = %s AND a.role = 'person' AND a.status = 'active'
            FOR SHARE OF a
            """,
            (application_id,),
        ).fetchone()
        updated = applicant and connection.execute(
            """
            UPDATE volunteer_applications SET status = %s
            WHERE id = %s AND status = 'pending' RETURNING id
            """,
            ("approved" if approved else "rejected", application_id),
        ).fetchone()
        if not updated:
            abort(409, "Заявлението вече е разгледано или профилът е премахнат.")
    return success("Заявлението на доброволеца е одобрено." if approved else "Заявлението на доброволеца е отхвърлено.")


def record_adjustment(connection, fund_id, delta_cents, balance_after_cents, reason):
    connection.execute(
        """
        INSERT INTO sponsor_budget_adjustments
            (fund_id, admin_id, delta_cents, balance_after_cents, reason)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (fund_id, g.admin.id, delta_cents, balance_after_cents, reason),
    )


@routes.post("/sponsors")
def create_sponsor():
    try:
        fields = SponsorFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_dashboard(
            "Въведете име, валиден имейл, парола от поне 12 знака и начална сума до 21 474 836,47 €.", 400
        )

    password_hash = db.hash_password(fields.password)
    with db.connect() as connection:
        account = connection.execute(
            """
            INSERT INTO accounts (email, display_name, role, status, password_hash)
            VALUES (%s, %s, 'sponsor', 'active', %s)
            ON CONFLICT (email) DO NOTHING RETURNING id
            """,
            (fields.email, fields.display_name, password_hash),
        ).fetchone()
        if account:
            balance = fields.amount_cents
            fund_id = connection.execute(
                "INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (%s, %s) RETURNING id",
                (account[0], balance),
            ).fetchone()[0]
            if balance:
                record_adjustment(connection, fund_id, balance, balance, "Начален бюджет")
    if account is None:
        return render_dashboard("Вече има профил с този имейл.", 409)
    return success("Спонсорският профил и началният бюджет са създадени.")


@routes.post("/sponsors/<int:account_id>/budget")
def adjust_budget(account_id):
    account_id = target_id(account_id)
    try:
        fields = BudgetFields.model_validate(request.form.to_dict())
    except ValidationError:
        return render_dashboard(
            "Изберете действие и въведете положителна сума с до два десетични знака и основание до 300 знака.", 400
        )

    with db.connect() as connection:
        # Account and fund rows follow the same lock order as sponsored reservations.
        if fields.delta_cents < 0:
            funds = slots.lock_sponsor_funds(connection)
            if sum(balance for _, balance in funds) + fields.delta_cents < slots.reserved_draw_budget(connection):
                abort(409, "Част от бюджета е заделена за активни кодове от жребия.")
        owner = connection.execute(
            """
            SELECT id FROM accounts
            WHERE id = %s AND role = 'sponsor' AND status = 'active'
            FOR SHARE
            """,
            (account_id,),
        ).fetchone()
        fund = owner and connection.execute(
            "SELECT id, balance_cents FROM sponsor_funds WHERE sponsor_id = %s FOR UPDATE",
            (account_id,),
        ).fetchone()
        if not fund:
            abort(409, "Профилът няма активен спонсорски фонд.")
        fund_id, old_balance = fund
        balance = old_balance + fields.delta_cents
        if not 0 <= balance <= MAX_BALANCE_CENTS:
            abort(409, "След промяната бюджетът трябва да е между 0 и 21 474 836,47 €.")
        connection.execute(
            "UPDATE sponsor_funds SET balance_cents = %s WHERE id = %s", (balance, fund_id)
        )
        record_adjustment(connection, fund_id, fields.delta_cents, balance, fields.reason)
    return success("Бюджетът е променен и корекцията е записана.")


def refund_unused_visits(connection, outstanding, expected):
    if expected != sum(order.unused_visits for order in outstanding):
        abort(409, "Броят на посещенията се е променил. Презаредете панела и проверете отново.")
    try:
        return course_refunds.resolve(connection, outstanding, g.admin.id)
    except course_refunds.BalanceOverflow:
        abort(409, "Възстановяването надвишава допустимия баланс на фонд. Коригирайте бюджета.")


@routes.post("/accounts/<int:account_id>/refund-courses")
def refund_participant_courses(account_id):
    account_id = target_id(account_id)
    try:
        fields = CourseRefundFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Потвърдете възстановяването на предплатените посещения.")

    with db.connect() as connection:
        owner = connection.execute(
            """
            SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active'
            FOR UPDATE
            """,
            (account_id,),
        ).fetchone()
        if owner is None:
            abort(404, "Няма активен участник с този профил.")
        if auth.unresolved_booking_id(connection, account_id) is not None:
            abort(409, "Първо уредете предстоящите или текущите резервации на участника.")
        outstanding = course_refunds.outstanding(connection, account_id, "person", lock=True)
        visits = refund_unused_visits(connection, outstanding, fields.expected_unused_visits)
    return success(f"Записано е демо възстановяване за {visits} посещения.")


@routes.post("/accounts/<int:account_id>/remove")
def remove_account(account_id):
    account_id = target_id(account_id)
    try:
        fields = RemovalFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Потвърдете, че искате да премахнете профила.")

    refunded_visits = 0
    with db.connect() as connection:
        sponsor = connection.execute(
            """
            SELECT f.id FROM accounts AS a JOIN sponsor_funds AS f ON f.sponsor_id = a.id
            WHERE a.id = %s AND a.role = 'sponsor' AND a.status = 'active'
            """,
            (account_id,),
        ).fetchone()
        if sponsor is not None:
            funds = slots.lock_sponsor_funds(connection, exclusive_accounts=True)
            if sum(balance for fund_id, balance in funds if fund_id != sponsor[0]) < slots.reserved_draw_budget(connection):
                abort(409, "Бюджетът на спонсора покрива активни кодове от жребия.")
        account = connection.execute(
            "SELECT role, status FROM accounts WHERE id = %s FOR UPDATE", (account_id,)
        ).fetchone()
        if account is None:
            abort(404, "Профилът вече е премахнат.")
        role, status = account
        if role == "admin":
            abort(403, "Администраторски профили не могат да бъдат премахвани.")

        if role in ("person", "specialist"):
            booking_id = auth.unresolved_booking_id(connection, account_id)
            if booking_id is not None:
                abort(
                    409,
                    f"Профилът има предстояща или текуща резервация № {booking_id}. "
                    "Отменете часа през таблото на специалиста или изчакайте да приключи.",
                )

        if role in ("person", "specialist"):
            outstanding = course_refunds.outstanding(connection, account_id, role, lock=True)
            if outstanding and fields.refund_courses != "yes":
                abort(409, "Профилът има неизползвани предплатени посещения. Потвърдете възстановяването им.")
            if outstanding:
                refunded_visits = refund_unused_visits(connection, outstanding, fields.expected_unused_visits)

        if role == "specialist":
            course_support.retire_specialist_requests(connection, account_id)

        connection.execute(
            """
            DELETE FROM slots AS s
            WHERE s.specialist_id = %s AND s.starts_at > now()
              AND NOT EXISTS (SELECT 1 FROM bookings WHERE slot_id = s.id)
              AND NOT EXISTS (SELECT 1 FROM participant_orders WHERE slot_id = s.id)
            """,
            (account_id,),
        )
        protected = connection.execute(
            """
            SELECT EXISTS (SELECT 1 FROM slots WHERE specialist_id = %(id)s)
                OR EXISTS (SELECT 1 FROM bookings WHERE person_id = %(id)s)
                OR EXISTS (SELECT 1 FROM sponsor_funds WHERE sponsor_id = %(id)s)
                OR EXISTS (SELECT 1 FROM participant_orders WHERE person_id = %(id)s)
                OR EXISTS (SELECT 1 FROM session_courses WHERE specialist_id = %(id)s)
                OR EXISTS (SELECT 1 FROM checkout_promotions WHERE person_id = %(id)s OR specialist_id = %(id)s)
                OR EXISTS (SELECT 1 FROM volunteer_applications WHERE account_id = %(id)s)
                OR EXISTS (SELECT 1 FROM booking_messages WHERE sender_id = %(id)s)
            """,
            {"id": account_id},
        ).fetchone()[0]
        if protected:
            if status == "disabled" and not refunded_visits:
                abort(409, "Профилът вече е деактивиран. Свързаните записи се запазват.")
            connection.execute("UPDATE accounts SET status = 'disabled' WHERE id = %s", (account_id,))
            connection.execute("DELETE FROM web_sessions WHERE account_id = %s", (account_id,))
        else:
            connection.execute("DELETE FROM accounts WHERE id = %s", (account_id,))
    if refunded_visits:
        return success(
            f"Достъпът до профила е прекратен. Записано е демо възстановяване за {refunded_visits} посещения."
        )
    if protected:
        return success("Достъпът до профила е прекратен. Свързаните записи са запазени.")
    return success("Профилът е изтрит.")
