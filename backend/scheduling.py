"""Private requests for alternative appointment times."""

from datetime import UTC
from typing import Annotated, Literal

from flask import Blueprint, abort, redirect, render_template, request, url_for
from psycopg.rows import dict_row
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    FutureDatetime,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from backend import auth, db, localities, slots

routes = Blueprint("scheduling", __name__, url_prefix="/schedule-requests")
Identifier = Annotated[int, Field(ge=1, le=2**63 - 1)]
identifier_type = TypeAdapter(Identifier)


class RequestFields(BaseModel):
    preferred_at: Annotated[FutureDatetime, BeforeValidator(slots.SlotFields.parse_utc)]
    action: Literal["request", "availability"] = "request"


class ResponseFields(BaseModel):
    decision: Literal["offer", "decline"]
    slot_id: Identifier | None = None

    @model_validator(mode="after")
    def require_slot_for_offer(self):
        if self.decision == "offer" and self.slot_id is None:
            raise ValueError("Choose a slot for the offer.")
        return self


def scheduling_account(*roles):
    account = auth.current_account()
    if account is None:
        if request.method == "POST":
            abort(401, "Влезте в профила си, за да продължите.")
        return None
    if account.status != "active" or account.role not in roles:
        abort(403, "Профилът ви няма достъп до тези заявки.")
    return account


def target_id(value):
    try:
        return identifier_type.validate_python(value)
    except ValidationError:
        abort(404)


def time_filters(value):
    utc = value.astimezone(UTC)
    return {"day": utc.date().isoformat(), "time": utc.strftime("%H:%M")}


def lock_actors(connection, person_id, specialist_id):
    actors = dict(connection.execute(
        """
        SELECT id, role FROM accounts
        WHERE id IN (%s, %s) AND status = 'active'
        ORDER BY id FOR SHARE
        """,
        (person_id, specialist_id),
    ))
    if actors.get(person_id) != "person" or actors.get(specialist_id) != "specialist":
        abort(409, "Профилът на участника или специалиста вече не е активен.")


@routes.get("")
def index():
    account = scheduling_account("person", "specialist")
    if account is None:
        return redirect(url_for("auth.login"), code=303)

    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        has_voucher = account.role == "person" and slots.has_first_session_voucher(connection, account.id)
        requests = cursor.execute(
            """
            SELECT r.id, r.specialist_id, r.preferred_at, s.id AS offered_slot_id, s.starts_at AS offered_at, s.delivery,
                   CASE WHEN %(role)s = 'specialist' AND s.kind = 'sponsored' THEN 'standard' ELSE s.kind END AS kind,
                   r.preferred_at > now() AS can_compare,
                   person.display_name AS person, therapist.display_name AS therapist,
                   CASE
                       WHEN r.status = 'pending' AND r.preferred_at <= now() THEN 'expired'
                       WHEN r.status = 'offered' AND s.cancelled_at IS NULL
                           AND b.person_id = r.person_id THEN 'booked'
                       WHEN r.status IN ('pending', 'offered')
                           AND (person.status <> 'active' OR therapist.status <> 'active') THEN 'unavailable'
                       WHEN r.status <> 'offered' THEN r.status
                       WHEN s.id IS NULL OR s.cancelled_at IS NOT NULL
                           OR s.starts_at <= now() OR b.id IS NOT NULL THEN 'unavailable'
                       WHEN %(role)s = 'person' AND NOT %(has_voucher)s
                           AND s.kind IN ('sponsored', 'specialist_donated') THEN 'unavailable'
                       ELSE 'offered'
                   END AS state
            FROM schedule_requests AS r
            JOIN accounts AS person ON person.id = r.person_id
            JOIN accounts AS therapist ON therapist.id = r.specialist_id
            LEFT JOIN slots AS s ON s.id = r.offered_slot_id AND s.specialist_id = r.specialist_id
            LEFT JOIN bookings AS b ON b.slot_id = s.id
            WHERE (%(role)s = 'person' AND person.id = %(viewer)s AND person.status = 'active')
               OR (%(role)s = 'specialist' AND therapist.id = %(viewer)s AND therapist.status = 'active')
            ORDER BY (r.status = 'pending' AND r.preferred_at > now()) DESC, r.created_at DESC, r.id DESC
            """,
            {"role": account.role, "viewer": account.id, "has_voucher": has_voucher},
        ).fetchall()
        offer_slots = []
        if account.role == "specialist" and any(row["state"] == "pending" for row in requests):
            offer_slots = cursor.execute(
                """
                SELECT s.id, s.kind, s.starts_at, s.delivery
                FROM slots AS s
                WHERE s.specialist_id = %s AND s.starts_at > now() AND s.cancelled_at IS NULL
                  AND s.kind IN ('standard', 'reduced')
                  AND NOT EXISTS (SELECT 1 FROM bookings AS b WHERE b.slot_id = s.id)
                ORDER BY s.starts_at
                """,
                (account.id,),
            ).fetchall()

    for row in requests:
        row["preferred_filters"] = time_filters(row["preferred_at"])
        if row["offered_at"] is not None:
            row["offer_filters"] = {**time_filters(row["offered_at"]), "delivery": row["delivery"]}
    return render_template(
        "scheduling.html", account=account, requests=requests, offer_slots=offer_slots,
        booking_types=slots.BOOKING_TYPES, delivery_labels=auth.DELIVERY_LABELS,
    )


@routes.route("/therapists/<int:specialist_id>", methods=["GET", "POST"])
def request_time(specialist_id):
    account = scheduling_account("person")
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    specialist_id = target_id(specialist_id)

    with db.connect() as connection:
        specialist = connection.execute(
            f"""
            SELECT a.display_name FROM accounts AS a LEFT JOIN account_profiles AS p ON p.account_id = a.id
            WHERE a.id = %s AND a.role = 'specialist' AND a.status = 'active' AND ({localities.BURGAS_PROFILE})
            """,
            (specialist_id,),
        ).fetchone()
        if specialist is None:
            abort(404, "Този специалист не е наличен.")

        error, preferred_at, status = None, "", 200
        if request.method == "GET":
            day, time = request.args.get("day"), request.args.get("time")
            if day and time:
                try:
                    prefill = RequestFields(preferred_at=f"{day}T{time}").preferred_at
                except ValidationError:
                    pass
                else:
                    preferred_at = prefill.strftime("%Y-%m-%dT%H:%M")
        else:
            values = request.form.to_dict()
            preferred_at = values.get("preferred_at", "")[:16]
            try:
                fields = RequestFields.model_validate(values)
            except ValidationError:
                error, status = "Изберете бъдещи дата и час (UTC).", 400
            else:
                if fields.action == "availability":
                    return redirect(url_for(
                        "slots.dashboard", other_than=specialist_id, **time_filters(fields.preferred_at),
                    ), code=303)

                lock_actors(connection, account.id, specialist_id)
                connection.execute(
                    """
                    UPDATE schedule_requests SET status = 'expired'
                    WHERE person_id = %s AND specialist_id = %s AND status = 'pending'
                      AND preferred_at <= clock_timestamp()
                    """,
                    (account.id, specialist_id),
                )
                # Return the chosen time even if a concurrent request already owns the pending pair.
                stored = connection.execute(
                    """
                    INSERT INTO schedule_requests (person_id, specialist_id, preferred_at)
                    SELECT %s, %s, %s WHERE %s > clock_timestamp()
                    ON CONFLICT (person_id, specialist_id) WHERE status = 'pending' DO UPDATE
                    SET preferred_at = schedule_requests.preferred_at
                    RETURNING preferred_at
                    """,
                    (account.id, specialist_id, fields.preferred_at, fields.preferred_at),
                ).fetchone()
                if stored is None:
                    error, status = "Избраният час вече е започнал. Изберете бъдещи дата и час (UTC).", 400
                elif stored[0] != fields.preferred_at:
                    error, status = "Вече имате заявка към този специалист, която очаква отговор.", 409
                else:
                    return redirect(url_for("scheduling.index"), code=303)

    return render_template(
        "scheduling.html", account=account, specialist_id=specialist_id,
        specialist_name=auth.specialist_display_name(specialist[0], specialist_id),
        preferred_at=preferred_at, error=error,
    ), status


@routes.post("/<int:request_id>/respond")
def respond(request_id):
    account = scheduling_account("specialist")
    request_id = target_id(request_id)
    try:
        fields = ResponseFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Изберете свободен час или отклонете заявката.")

    with db.connect() as connection:
        owner = connection.execute(
            "SELECT person_id FROM schedule_requests WHERE id = %s AND specialist_id = %s",
            (request_id, account.id),
        ).fetchone()
        if owner is None:
            abort(404)
        lock_actors(connection, owner[0], account.id)

        slot_id = fields.slot_id if fields.decision == "offer" else None
        if slot_id is not None:
            slot = connection.execute(
                """
                SELECT id FROM slots WHERE id = %s AND specialist_id = %s
                  AND kind IN ('standard', 'reduced')
                FOR UPDATE
                """,
                (slot_id, account.id),
            ).fetchone()
            available = slot and connection.execute(
                """
                SELECT id FROM slots AS s WHERE s.id = %s AND s.cancelled_at IS NULL
                  AND s.starts_at > clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM bookings AS b WHERE b.slot_id = s.id)
                """,
                (slot_id,),
            ).fetchone()
            if not available:
                abort(409, "Този час вече не е наличен. Изберете свободен час от таблото си.")

        updated = connection.execute(
            """
            UPDATE schedule_requests SET status = %s, offered_slot_id = %s
            WHERE id = %s AND specialist_id = %s AND status = 'pending'
              AND preferred_at > clock_timestamp()
            """,
            ("offered" if fields.decision == "offer" else "declined", slot_id, request_id, account.id),
        )
        if updated.rowcount != 1:
            abort(409, "Заявката вече е разгледана или е изтекла.")
    return redirect(url_for("scheduling.index"), code=303)
