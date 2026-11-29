"""Resolve unused simulated course visits before an account is closed."""

from collections import defaultdict
from typing import NamedTuple
from uuid import UUID


class BalanceOverflow(Exception):
    """A refund would exceed the supported balance of an original fund."""


class UnusedCourse(NamedTuple):
    order_id: UUID
    participant_cents: int
    unused_visits: int
    paid_to_specialist: int


def outstanding(connection, account_id, role, *, lock=False):
    owner = "person_id" if role == "person" else "specialist_id"
    if lock:
        # Participant and specialist removal can cover the same course purchase.
        connection.execute(
            f"""
            SELECT o.id FROM participant_orders AS o
            JOIN unused_course_orders AS course ON course.id = o.id
            WHERE course.{owner} = %s ORDER BY o.id FOR UPDATE OF o
            """,
            (account_id,),
        ).fetchall()
    rows = connection.execute(
        f"""
        SELECT id, charge_cents, unused_visits, paid_to_specialist
        FROM unused_course_orders WHERE {owner} = %s ORDER BY id
        """,
        (account_id,),
    ).fetchall()
    return [UnusedCourse(*row) for row in rows]


def allocate_refund(paid, used):
    total = sum(paid)
    refundable = max(0, total - used)
    if refundable == 0:
        return [0] * len(paid)

    shares, remainders = zip(*(divmod(amount * refundable, total) for amount in paid), strict=True)
    allocated = list(shares)
    # Assign leftover cents by remainder, with the participant and then fund ID as stable tie breaks.
    for index in sorted(range(len(paid)), key=remainders.__getitem__, reverse=True)[:refundable - sum(shares)]:
        allocated[index] += 1
    return allocated


def resolve(connection, orders, admin_id):
    """Record simulated refunds after locking the account and course orders."""
    original_funding = defaultdict(list)
    for order_id, fund_id, cents in connection.execute(
        """
        SELECT order_id, fund_id, amount_cents FROM course_funding_entries
        WHERE order_id = ANY(%s) ORDER BY order_id, fund_id
        """,
        ([order.order_id for order in orders],),
    ):
        original_funding[order_id].append((fund_id, cents))

    participant_refunds = []
    funding_refunds = []
    returned = defaultdict(int)
    for order in orders:
        original = original_funding[order.order_id]
        participant, *funding = allocate_refund(
            [order.participant_cents, *(cents for _, cents in original)], order.paid_to_specialist,
        )
        participant_refunds.append((order.order_id, admin_id, order.unused_visits, participant))
        for (fund_id, _), cents in zip(original, funding, strict=True):
            if cents:
                funding_refunds.append((order.order_id, fund_id, cents))
                returned[fund_id] += cents

    balances = connection.execute(
        """
        SELECT id, balance_cents FROM sponsor_funds WHERE id = ANY(%s::bigint[])
        ORDER BY sponsor_id NULLS LAST FOR UPDATE
        """,
        (list(returned),),
    ).fetchall()
    if any(balance + returned[fund_id] > 2**31 - 1 for fund_id, balance in balances):
        raise BalanceOverflow

    with connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO course_refunds (order_id, admin_id, unused_visits, participant_cents)
            VALUES (%s, %s, %s, %s)
            """,
            participant_refunds,
        )
        cursor.executemany(
            "INSERT INTO course_funding_refunds (order_id, fund_id, amount_cents) VALUES (%s, %s, %s)",
            funding_refunds,
        )
        cursor.executemany(
            "UPDATE sponsor_funds SET balance_cents = %s WHERE id = %s",
            [(balance + returned[fund_id], fund_id) for fund_id, balance in balances],
        )
    return sum(order.unused_visits for order in orders)
