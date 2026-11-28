"""Budgeted weekly draws for participant-owned simulated checkout offers."""

from datetime import UTC, datetime, timedelta
from secrets import choice, token_hex

from psycopg.rows import dict_row

from backend import slots

DISCOUNT_PERCENT = 20
DISCOUNT_MAX_CENTS = 2_000
VOUCHER_MAX_CENTS = slots.BOOKING_TYPES["standard"].specialist_cents


def current_week():
    today = datetime.now(UTC).date()
    return today - timedelta(days=today.weekday())


def enter_week(connection, person_id, week):
    connection.execute("INSERT INTO funding_draws (week_start) VALUES (%s) ON CONFLICT DO NOTHING", (week,))
    open_week = connection.execute(
        "SELECT completed_at FROM funding_draws WHERE week_start = %s FOR SHARE", (week,)
    ).fetchone()
    # A request may spend a long time waiting for a draw around the UTC week boundary.
    if open_week[0] is not None or week != current_week():
        return False
    connection.execute(
        """
        INSERT INTO funding_draw_entries (week_start, person_id) VALUES (%s, %s)
        ON CONFLICT DO NOTHING
        """,
        (week, person_id),
    )
    return True


def resolve_draws(connection, week):
    # A separate advisory lock namespace lets checkout keep its per-participant locks.
    connection.execute("SELECT pg_advisory_xact_lock(44214, 1)")
    closed_draws = connection.execute(
        """
        SELECT week_start FROM funding_draws WHERE week_start < %s AND completed_at IS NULL
        ORDER BY week_start FOR UPDATE
        """,
        (week,),
    ).fetchall()
    if not closed_draws:
        return
    funds = slots.lock_sponsor_funds(connection)
    available = sum(balance for _, balance in funds) - slots.reserved_draw_budget(connection)
    with connection.cursor(row_factory=dict_row) as cursor:
        for (draw_week,) in closed_draws:
            candidates = cursor.execute(
                """
                SELECT a.id, NOT EXISTS (
                    SELECT 1 FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
                    WHERE b.person_id = a.id AND s.cancelled_at IS NULL
                ) AS first_visit
                FROM funding_draw_entries AS e JOIN accounts AS a ON a.id = e.person_id
                WHERE e.week_start = %s AND a.role = 'person' AND a.status = 'active'
                  AND NOT EXISTS (
                      SELECT 1 FROM checkout_promotions AS p WHERE p.person_id = a.id
                        AND p.active_until > clock_timestamp()
                        AND NOT EXISTS (
                            SELECT 1 FROM participant_orders AS o WHERE o.promotion_id = p.id
                              AND o.status = 'credited' AND o.released_at IS NULL
                        )
                  )
                ORDER BY a.id
                """,
                (draw_week,),
            ).fetchall()
            first_visits = [candidate for candidate in candidates if candidate["first_visit"]]
            if first_visits and available >= VOUCHER_MAX_CENTS:
                winner = choice(first_visits)
                award(cursor, draw_week, winner["id"], "voucher", "session", 100, VOUCHER_MAX_CENTS)
                available -= VOUCHER_MAX_CENTS
                candidates.remove(winner)
            if candidates and available >= DISCOUNT_MAX_CENTS:
                award(cursor, draw_week, choice(candidates)["id"], "discount", "both", DISCOUNT_PERCENT, DISCOUNT_MAX_CENTS)
                available -= DISCOUNT_MAX_CENTS
            cursor.execute(
                "UPDATE funding_draws SET completed_at = clock_timestamp() WHERE week_start = %s",
                (draw_week,),
            )


def award(cursor, week, person_id, kind, scope, percent, budget):
    cursor.execute(
        """
        INSERT INTO checkout_promotions (
            code, person_id, kind, scope, discount_percent, payer, active_until, draw_week, draw_budget_cents
        ) VALUES (%s, %s, %s, %s, %s, 'sponsor', clock_timestamp() + interval '14 days', %s, %s)
        """,
        ("DRAW-" + token_hex(12).upper(), person_id, kind, scope, percent, week, budget),
    )
