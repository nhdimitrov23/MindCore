"""Private affordability requests backed by the simulated sponsor fund."""

from decimal import Decimal
from secrets import token_hex
from typing import Annotated, Literal, NamedTuple

from pydantic import BaseModel, Field, StringConstraints

from backend import course_support, slots


class RequestFields(BaseModel):
    option: Literal["first_session"] | Annotated[int, Field(ge=1, le=2**63 - 1)]
    budget: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{1,3}([.,][0-9]{1,2})?$")]

    @property
    def budget_cents(self):
        return int(Decimal(self.budget.replace(",", ".")) * 100)


class ReviewFields(BaseModel):
    decision: Literal["approve", "decline"]


def lock_participant(connection, person_id):
    connection.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (person_id,))
    return connection.execute(
        "SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active' FOR SHARE",
        (person_id,),
    ).fetchone() is not None


def can_book_first_session(cursor, person_id):
    return cursor.execute(
        """
        SELECT NOT EXISTS (
            SELECT 1 FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
            WHERE b.person_id = %s AND s.cancelled_at IS NULL
        ) AS eligible
        """,
        (person_id,),
    ).fetchone()["eligible"]


def has_active_offer(connection, person_id):
    return connection.execute(
        f"""
        SELECT 1 FROM checkout_promotions AS p
        WHERE p.person_id = %s AND p.active_until > clock_timestamp()
          AND (p.support_budget_cents IS NOT NULL OR p.draw_budget_cents IS NOT NULL)
          AND {slots.VOUCHER_STILL_ELIGIBLE_FOR_HOLD}
          AND {course_support.OFFER_COURSE_AVAILABLE}
          AND NOT EXISTS (
              SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                AND o.status = 'credited' AND o.released_at IS NULL
          )
        LIMIT 1
        """,
        (person_id,),
    ).fetchone() is not None


def course_prices(course):
    standard = slots.BOOKING_TYPES["standard"].person_cents * course["session_count"]
    return standard, standard - standard * course["discount_percent"] // 100


class FundingBudget(NamedTuple):
    common_cents: int
    sponsor_cents: int
    held_cents: int

    @property
    def total_cents(self):
        return self.common_cents + self.sponsor_cents

    @property
    def available_cents(self):
        return self.total_cents - self.held_cents


def funding_budget(connection):
    """Read the fund balances and holds from the same PostgreSQL snapshot."""
    row = connection.execute(
        f"""
        SELECT COALESCE(sum(f.balance_cents) FILTER (WHERE f.sponsor_id IS NULL), 0),
               COALESCE(sum(f.balance_cents) FILTER (WHERE f.sponsor_id IS NOT NULL), 0),
               ({slots.RESERVED_DRAW_BUDGET})
        {slots.ELIGIBLE_FUNDS}
        """,
        {"excluding": None},
    ).fetchone()
    return FundingBudget(*map(int, row))


def available_budget(connection, *, lock=False):
    if not lock:
        return funding_budget(connection).available_cents
    balance = sum(cents for _, cents in slots.lock_sponsor_funds(connection))
    return int(balance - slots.reserved_draw_budget(connection))


def issue(cursor, person_id, course, budget_cents):
    if course is None:
        kind, scope, percent, reserved = "voucher", "session", 100, slots.BOOKING_TYPES["standard"].specialist_cents
    else:
        kind, scope = "discount", "course"
        _, price = course_prices(course)
        reserved = price - budget_cents
        percent = min(99, (reserved * 100 + price - 1) // price)
    if available_budget(cursor.connection, lock=True) < reserved:
        raise slots.InsufficientFunds
    return cursor.execute(
        """
        INSERT INTO checkout_promotions (
            code, person_id, kind, scope, discount_percent, payer, active_until, support_budget_cents
        ) VALUES (%s, %s, %s, %s, %s, 'sponsor', clock_timestamp() + interval '14 days', %s)
        RETURNING id
        """,
        ("SUPPORT-" + token_hex(12).upper(), person_id, kind, scope, percent, reserved),
    ).fetchone()["id"]
