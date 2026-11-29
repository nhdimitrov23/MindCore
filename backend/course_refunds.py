"""Resolve unused simulated course visits before a specialist is removed."""

from collections import defaultdict


class BalanceOverflow(Exception):
    """A refund would exceed the supported balance of an original fund."""


def outstanding(connection, specialist_id):
    return connection.execute(
        """
        SELECT id, charge_cents, session_count, unused_visits
        FROM unused_course_orders WHERE specialist_id = %s ORDER BY id
        """,
        (specialist_id,),
    ).fetchall()


def unused_share(cents, session_count, unused_visits):
    # Attribute fractional cents to the unused balance so the payer gets the remainder.
    return cents - cents * (session_count - unused_visits) // session_count


def resolve(connection, orders, admin_id):
    """Record simulated refunds while the specialist account is locked exclusively."""
    visit_counts = {order_id: (count, unused) for order_id, _, count, unused in orders}
    original_funding = connection.execute(
        """
        SELECT order_id, fund_id, amount_cents FROM course_funding_entries WHERE order_id = ANY(%s)
        """,
        (list(visit_counts),),
    ).fetchall()
    refund_entries = []
    returned = defaultdict(int)
    for order_id, fund_id, cents in original_funding:
        refund = unused_share(cents, *visit_counts[order_id])
        if refund:
            refund_entries.append((order_id, fund_id, refund))
            returned[fund_id] += refund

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
            [
                (order_id, admin_id, unused, unused_share(cents, count, unused))
                for order_id, cents, count, unused in orders
            ],
        )
        cursor.executemany(
            "INSERT INTO course_funding_refunds (order_id, fund_id, amount_cents) VALUES (%s, %s, %s)",
            refund_entries,
        )
        cursor.executemany(
            "UPDATE sponsor_funds SET balance_cents = %s WHERE id = %s",
            [(balance + returned[fund_id], fund_id) for fund_id, balance in balances],
        )
    return sum(unused for _, _, _, unused in orders)
