"""Local checkout for simulated sponsor contributions."""

import secrets
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from itsdangerous import BadData, URLSafeTimedSerializer
from psycopg.rows import dict_row
from pydantic import (
    UUID4,
    BaseModel,
    StringConstraints,
    ValidationError,
    field_validator,
)

from backend import auth, db

routes = Blueprint("funding", __name__, url_prefix="/sponsor/funding")
public_routes = Blueprint("public_funding", __name__)
MAX_BALANCE_CENTS = 2**31 - 1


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


class ContributionFields(AmountFields):
    contribution_id: UUID4

    @field_validator("amount")
    @classmethod
    def amount_is_positive(cls, amount):
        if Decimal(amount.replace(",", ".")) == 0:
            raise ValueError("Contribution must be positive.")
        return amount


class CheckoutFields(BaseModel):
    outcome: Literal["credited", "declined", "cancelled"]


def sponsor_language():
    return "en" if request.args.get("lang") == "en" else "bg"


def recent_contributions(sponsor_id):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            """
            SELECT c.id, c.amount_cents, c.status, c.created_at
            FROM sponsor_contributions AS c JOIN sponsor_funds AS f ON f.id = c.fund_id
            WHERE f.sponsor_id = %s
            ORDER BY c.created_at DESC, c.id DESC
            LIMIT 20
            """,
            (sponsor_id,),
        ).fetchall()


def lock_sponsor_fund(connection, sponsor_id):
    # Share the account-before-fund lock order used by bookings and admin adjustments.
    sponsor = connection.execute(
        """
        SELECT id FROM accounts
        WHERE id = %s AND role = 'sponsor' AND status = 'active' FOR UPDATE
        """,
        (sponsor_id,),
    ).fetchone()
    fund = sponsor and connection.execute(
        "SELECT id, balance_cents FROM sponsor_funds WHERE sponsor_id = %s FOR UPDATE",
        (sponsor_id,),
    ).fetchone()
    if fund is None:
        abort(404)
    return fund


def start_contribution(connection, fund_id, fields, *, browser_digest=None, legacy=False):
    inserted = connection.execute(
        """
        INSERT INTO sponsor_contributions (id, fund_id, amount_cents, browser_digest)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING RETURNING id
        """,
        (fields.contribution_id, fund_id, fields.amount_cents, browser_digest),
    ).fetchone()
    if inserted is None and connection.execute(
        """
        SELECT 1 FROM sponsor_contributions
        WHERE id = %s AND fund_id = %s
          AND (browser_digest IS NOT DISTINCT FROM %s OR (%s AND browser_digest IS NULL))
        """,
        (fields.contribution_id, fund_id, browser_digest, legacy),
    ).fetchone() is None:
        abort(404)


def resolve_contribution(connection, contribution_id, fund, *, public_donation=False):
    """Return false when crediting this pending contribution would overflow the fund."""
    fund_id, balance = fund
    pending = connection.execute(
        "SELECT status, amount_cents FROM sponsor_contributions WHERE id = %s AND fund_id = %s",
        (contribution_id, fund_id),
    ).fetchone()
    if pending is None:
        abort(404)
    if pending[0] != "pending":
        return True

    try:
        fields = CheckoutFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400)
    if fields.outcome == "credited":
        balance_after = balance + pending[1]
        total_after = balance_after
        if public_donation:
            credited_total, = connection.execute(
                """
                SELECT COALESCE(sum(amount_cents), 0) FROM sponsor_contributions
                WHERE fund_id = %s AND status = 'credited'
                """,
                (fund_id,),
            ).fetchone()
            total_after = credited_total + pending[1]
        if max(balance_after, total_after) > MAX_BALANCE_CENTS:
            return False
        connection.execute(
            "UPDATE sponsor_funds SET balance_cents = %s WHERE id = %s",
            (balance_after, fund_id),
        )
    connection.execute(
        "UPDATE sponsor_contributions SET status = %s, resolved_at = now() WHERE id = %s",
        (fields.outcome, contribution_id),
    )
    return True


def read_contribution(connection, contribution_id, sponsor_id=None, *, browser_digest=None, legacy=False):
    with connection.cursor(row_factory=dict_row) as cursor:
        contribution = cursor.execute(
            """
            SELECT c.id, c.amount_cents, c.status, c.created_at, c.resolved_at, f.balance_cents
            FROM sponsor_contributions AS c JOIN sponsor_funds AS f ON f.id = c.fund_id
            WHERE c.id = %s AND f.sponsor_id IS NOT DISTINCT FROM %s
              AND (
                  f.sponsor_id IS NOT NULL OR c.browser_digest = %s OR (%s AND c.browser_digest IS NULL)
              )
            """,
            (contribution_id, sponsor_id, browser_digest, legacy),
        ).fetchone()
    if contribution is None:
        abort(404)
    return contribution


@routes.route("/new", methods=["GET", "POST"])
def new_contribution():
    account = auth.require_role("sponsor")
    language = sponsor_language()
    amount = ""
    error = None

    with db.connect() as connection:
        if request.method == "POST":
            amount = request.form.get("amount", "")[:11]
            try:
                fields = ContributionFields.model_validate(request.form.to_dict())
            except ValidationError:
                error = "Enter a positive amount in euros with up to two decimal places." if language == "en" else (
                    "Въведете положителна сума в евро с до два знака след запетаята."
                )
            else:
                fund_id, _ = lock_sponsor_fund(connection, account.id)
                start_contribution(connection, fund_id, fields)
                return redirect(
                    url_for(".checkout", contribution_id=fields.contribution_id, lang=language), code=303
                )

        fund = connection.execute(
            "SELECT balance_cents FROM sponsor_funds WHERE sponsor_id = %s", (account.id,)
        ).fetchone()
        if fund is None:
            abort(404)

    return render_template(
        "funding_checkout.html",
        language=language,
        contribution=None,
        contribution_id=uuid4(),
        balance_cents=fund[0],
        amount=amount,
        error=error,
    ), 400 if error else 200


@routes.route("/<uuid:contribution_id>", methods=["GET", "POST"])
def checkout(contribution_id):
    account = auth.require_role("sponsor")
    language = sponsor_language()
    error = None

    with db.connect() as connection:
        if request.method == "POST":
            fund = lock_sponsor_fund(connection, account.id)
            if resolve_contribution(connection, contribution_id, fund):
                return redirect(url_for(".checkout", contribution_id=contribution_id, lang=language), code=303)
            error = "This contribution would exceed the demo fund limit." if language == "en" else (
                "Тази вноска надвишава лимита на демонстрационния фонд."
            )

        contribution = read_contribution(connection, contribution_id, account.id)

    return render_template(
        "funding_checkout.html",
        language=language,
        contribution=contribution,
        balance_cents=contribution["balance_cents"],
        error=error,
    ), 409 if error else 200


PARTNERSHIP_INTERESTS = {
    "contribution": "Дарение или спонсорство",
    "partnership": "Партньорство",
    "other": "Друг въпрос за екипа",
}


class PartnershipFields(BaseModel):
    name: auth.DisplayName
    email: auth.EmailAddress
    organization: auth.CityName = ""
    interest: Literal["contribution", "partnership", "other"]


@public_routes.route("/contact", methods=["GET", "POST"])
def contact():
    error = None
    values = {}
    if request.method == "POST":
        values = {key: request.form.get(key, "")[:limit] for key, limit in (
            ("name", 100), ("email", 254), ("organization", 100), ("interest", 20),
        )}
        try:
            fields = PartnershipFields.model_validate(request.form.to_dict())
        except ValidationError:
            error = "Проверете името, имейла, организацията и причината за контакт."
        else:
            auth.enforce_auth_limit("contact", fields.email)
            with db.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO partnership_inquiries (name, email, organization, interest)
                    VALUES (%(name)s, %(email)s, %(organization)s, %(interest)s)
                    """,
                    fields.model_dump(),
                )
            flash("Запитването е записано. Екипът може да отговори на посочения имейл.", "contact_success")
            return redirect(url_for(".contact"), code=303)
    return render_template(
        "partnership_contact.html", interests=PARTNERSHIP_INTERESTS, values=values, error=error,
    ), 400 if error else 200


def lock_public_fund(connection):
    return connection.execute(
        "SELECT id, balance_cents FROM sponsor_funds WHERE sponsor_id IS NULL FOR UPDATE"
    ).fetchone()


def donation_draft_signer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="public-donation-draft")


def donation_browser_key():
    key = session.get(auth.DONATION_BROWSER_KEY)
    if auth.session_digest(key) is None:
        key = session[auth.DONATION_BROWSER_KEY] = secrets.token_urlsafe(32)
    return key


@public_routes.route("/donate", methods=["GET", "POST"])
def donate():
    simulation_available = not current_app.config["PUBLIC_ORIGIN"]
    error = None
    amount = ""
    contribution_id = draft = None
    if request.method == "POST":
        if not simulation_available:
            abort(403)
        amount = request.form.get("amount", "")[:11]
        try:
            fields = ContributionFields.model_validate(request.form.to_dict())
        except ValidationError:
            error = "Въведете положителна сума в евро с до два знака след запетаята."
        else:
            reference = str(fields.contribution_id)
            browser = donation_browser_key()
            browser_digest = auth.session_digest(browser)
            legacy = reference in session.get(auth.LEGACY_DONATION_IDS_KEY, ())
            if not legacy:
                try:
                    signed = donation_draft_signer().loads(request.form.get("donation_draft", ""), max_age=3600)
                except BadData:
                    abort(400, "Формулярът за дарение е изтекъл. Отворете го отново.")
                if signed != [reference, browser_digest.hex()]:
                    abort(404)

            auth.enforce_auth_limit("donation", "public")
            with db.connect() as connection:
                fund_id, _ = lock_public_fund(connection)
                start_contribution(connection, fund_id, fields, browser_digest=browser_digest, legacy=legacy)
            return redirect(url_for(".donation_checkout", contribution_id=fields.contribution_id), code=303)

    if simulation_available:
        contribution_id = str(uuid4())
        browser_digest = auth.session_digest(donation_browser_key())
        draft = donation_draft_signer().dumps([contribution_id, browser_digest.hex()])
    return render_template(
        "community_donate.html", simulation_available=simulation_available, amount=amount,
        contribution_id=contribution_id, draft=draft, error=error,
    ), 400 if error else 200


@public_routes.route("/donate/<uuid:contribution_id>", methods=["GET", "POST"])
def donation_checkout(contribution_id):
    if current_app.config["PUBLIC_ORIGIN"]:
        abort(404)
    browser_digest = auth.session_digest(session.get(auth.DONATION_BROWSER_KEY))
    legacy = str(contribution_id) in session.get(auth.LEGACY_DONATION_IDS_KEY, ())
    if browser_digest is None and not legacy:
        abort(404)

    error = None
    with db.connect() as connection:
        contribution = read_contribution(connection, contribution_id, browser_digest=browser_digest, legacy=legacy)
        if request.method == "POST":
            fund = lock_public_fund(connection)
            if resolve_contribution(connection, contribution_id, fund, public_donation=True):
                return redirect(url_for(".donation_checkout", contribution_id=contribution_id), code=303)
            error = "Тази вноска надвишава лимита на примерния фонд."
    return render_template(
        "funding_checkout.html", language="bg", public_donation=True, contribution=contribution, error=error,
    ), 409 if error else 200
