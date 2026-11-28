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

from backend import auth, db
from backend.slots import BOOKING_TYPES

routes = Blueprint("admin", __name__, url_prefix="/admin")
MAX_BALANCE_CENTS = 2**31 - 1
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


class AmountFields(BaseModel):
    amount: Annotated[str, StringConstraints(
        strip_whitespace=True, pattern=r"^[0-9]{1,8}([.,][0-9]{1,2})?$"
    )]

    @field_validator("amount")
    @classmethod
    def amount_fits_balance(cls, amount):
        if Decimal(amount.replace(",", ".")) * 100 > MAX_BALANCE_CENTS:
            raise ValueError("Amount exceeds the maximum balance.")
        return amount

    @property
    def amount_cents(self):
        return int(Decimal(self.amount.replace(",", ".")) * 100)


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
    if request.method == "POST":
        auth.require_csrf()


def target_id(value):
    try:
        return AccountTarget(id=value).id
    except ValidationError:
        abort(404)


def render_dashboard(error=None, status=200):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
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
            SELECT a.id, a.email, a.display_name, p.account_id IS NOT NULL AS ready,
                   p.city, p.office_address, p.qualification
            FROM accounts AS a LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE a.role = 'specialist' AND a.status = 'pending'
            ORDER BY a.id
            """
        ).fetchall()
        volunteers = cursor.execute(
            """
            SELECT v.id, v.university, v.study_year, v.created_at, a.email, a.display_name
            FROM volunteer_applications AS v JOIN accounts AS a ON a.id = v.account_id
            WHERE v.status = 'pending' AND a.status = 'active'
            ORDER BY v.created_at, v.id
            """
        ).fetchall()
        accounts = cursor.execute(
            "SELECT id, email, display_name, role, status FROM accounts ORDER BY role, email"
        ).fetchall()
        sponsors = cursor.execute(
            """
            SELECT a.id, a.display_name, a.status, f.balance_cents
            FROM sponsor_funds AS f JOIN accounts AS a ON a.id = f.sponsor_id
            WHERE a.role = 'sponsor'
            ORDER BY a.display_name, a.id
            """
        ).fetchall()
        adjustments = cursor.execute(
            """
            SELECT s.display_name AS sponsor, a.display_name AS admin_name,
                   j.delta_cents, j.balance_after_cents, j.reason, j.created_at
            FROM sponsor_budget_adjustments AS j
            JOIN sponsor_funds AS f ON f.id = j.fund_id
            JOIN accounts AS s ON s.id = f.sponsor_id
            JOIN accounts AS a ON a.id = j.admin_id
            ORDER BY j.id DESC
            LIMIT 20
            """
        ).fetchall()
    return render_template(
        "admin.html",
        upcoming=upcoming,
        specialists=specialists,
        volunteers=volunteers,
        accounts=accounts,
        sponsors=sponsors,
        adjustments=adjustments,
        active_budget=sum(s["balance_cents"] for s in sponsors if s["status"] == "active"),
        booking_types=BOOKING_TYPES,
        role_labels=ROLE_LABELS,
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


@routes.post("/specialists/<int:account_id>/review")
def review_specialist(account_id):
    account_id = target_id(account_id)
    approved = review_decision() == "approve"
    with db.connect() as connection:
        candidate = connection.execute(
            """
            SELECT id FROM accounts
            WHERE id = %s AND role = 'specialist' AND status = 'pending'
            FOR UPDATE
            """,
            (account_id,),
        ).fetchone()
        if candidate is None:
            abort(409, "Заявлението вече е разгледано или профилът е премахнат.")
        if approved and connection.execute(
            "SELECT account_id FROM account_profiles WHERE account_id = %s", (account_id,)
        ).fetchone() is None:
            abort(409, "Специалистът трябва да попълни профила си преди одобрение.")
        connection.execute(
            "UPDATE accounts SET status = %s WHERE id = %s",
            ("active" if approved else "disabled", account_id),
        )
        if not approved:
            connection.execute("DELETE FROM web_sessions WHERE account_id = %s", (account_id,))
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


@routes.post("/accounts/<int:account_id>/remove")
def remove_account(account_id):
    account_id = target_id(account_id)
    try:
        RemovalFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Потвърдете, че искате да премахнете профила.")

    with db.connect() as connection:
        account = connection.execute(
            "SELECT role, status FROM accounts WHERE id = %s FOR UPDATE", (account_id,)
        ).fetchone()
        if account is None:
            abort(404, "Профилът вече е премахнат.")
        role, status = account
        if role == "admin":
            abort(403, "Администраторски профили не могат да бъдат премахвани.")

        connection.execute(
            """
            DELETE FROM slots AS s
            WHERE s.specialist_id = %s AND s.starts_at > now()
              AND NOT EXISTS (SELECT 1 FROM bookings WHERE slot_id = s.id)
            """,
            (account_id,),
        )
        protected = connection.execute(
            """
            SELECT EXISTS (SELECT 1 FROM slots WHERE specialist_id = %(id)s)
                OR EXISTS (SELECT 1 FROM bookings WHERE person_id = %(id)s)
                OR EXISTS (SELECT 1 FROM sponsor_funds WHERE sponsor_id = %(id)s)
                OR EXISTS (SELECT 1 FROM volunteer_applications WHERE account_id = %(id)s)
                OR EXISTS (SELECT 1 FROM booking_messages WHERE sender_id = %(id)s)
            """,
            {"id": account_id},
        ).fetchone()[0]
        if protected:
            if status == "disabled":
                abort(409, "Профилът вече е деактивиран. Свързаните записи се запазват.")
            connection.execute("UPDATE accounts SET status = 'disabled' WHERE id = %s", (account_id,))
            connection.execute("DELETE FROM web_sessions WHERE account_id = %s", (account_id,))
        else:
            connection.execute("DELETE FROM accounts WHERE id = %s", (account_id,))
    if protected:
        return success("Достъпът до профила е прекратен. Свързаните записи са запазени.")
    return success("Профилът е изтрит.")
