"""Opt-in anonymous requests and bounded offers from approved providers."""

from typing import Annotated, Literal
from uuid import uuid4

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, field_validator

from backend import auth, db, localities

routes = Blueprint("matching", __name__, url_prefix="/matching")
THERAPY_TOPICS = {
    "depression": "Депресивни състояния и потиснатост",
    "anxiety": "Тревожност, страхове и паника",
    "stress": "Стрес и прегаряне",
    "trauma": "Травма и трудни преживявания",
    "abuse": "Насилие и злоупотреба",
    "addiction": "Зависимости",
    "grief": "Скръб и загуба",
    "relationships": "Взаимоотношения и семейни трудности",
    "self_esteem": "Самооценка и увереност",
    "eating": "Хранене и отношение към тялото",
    "sleep": "Проблеми със съня",
    "life_changes": "Житейски промени и адаптация",
    "other": "Друго",
}
TOPICS = {
    **THERAPY_TOPICS,
    "affordable": "По-достъпен час",
    "booking": "Помощ със запазването на час",
    "options": "Ориентация във видовете часове",
}
GUIDANCE = {
    "affordable": (
        "Сравнете стандартните и намалените часове. Крайната сума се показва преди потвърждение на резервацията.",
        "Сравнете видовете часове", "slots.session_choices",
    ),
    "booking": (
        "Изберете дата в календара, проверете формата на срещата и отворете избрания свободен час, за да прегледате резервацията.",
        "Отворете календара", "slots.dashboard",
    ),
    "options": (
        "В каталога можете да проверите кой предлага онлайн или присъствени срещи. Вижте как се запазва час през платформата.",
        "Как работи Mind Core", "how_it_works",
    ),
}


class RequestFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    consent: Literal["yes"]

    @field_validator("topic")
    @classmethod
    def check_topic(cls, value):
        if value not in THERAPY_TOPICS:
            raise ValueError("Select a therapy topic.")
        return value

    @field_validator("description")
    @classmethod
    def check_description(cls, value):
        if any(ord(character) < 32 and character not in "\t\n\r" for character in value):
            raise ValueError("Use plain text.")
        return value


class DecisionFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accept", "decline"]


def matching_account():
    account = auth.current_account()
    if account is None:
        if request.method == "POST":
            abort(401, "Влезте в профила си, за да продължите.")
        return None
    if account.status != "active" or account.role not in ("person", "specialist"):
        abort(403, "Профилът ви няма достъп до частните заявки.")
    return account


def active_role(cursor, account_id):
    row = cursor.execute(
        f"""
        SELECT a.role FROM accounts AS a LEFT JOIN account_profiles AS p ON p.account_id = a.id
        WHERE a.id = %s AND a.status = 'active' AND (a.role <> 'specialist' OR ({localities.BURGAS_PROFILE}))
        FOR SHARE OF a
        """,
        (account_id,),
    ).fetchone()
    return row["role"] if row else None


def provider_kind(cursor, account_id, role):
    if role == "specialist":
        return "specialist"
    if role == "person" and cursor.execute(
        "SELECT 1 FROM volunteer_applications WHERE account_id = %s AND status = 'approved' FOR SHARE",
        (account_id,),
    ).fetchone():
        return "volunteer"
    return None


def require_provider(cursor, account_id):
    kind = provider_kind(cursor, account_id, active_role(cursor, account_id))
    if kind is None:
        abort(403, "Заявките са достъпни за одобрени специалисти и доброволци.")
    return kind


def require_participant(cursor, account_id):
    if active_role(cursor, account_id) != "person":
        abort(403, "Това действие изисква активен профил на участник.")


def form_fields():
    fields = request.form.to_dict()
    fields.pop("csrf_token", None)
    return fields


@routes.get("")
def index():
    account = matching_account()
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    if account.role == "specialist":
        return redirect(url_for("matching.browse"), code=303)
    return render_participant(account)


def render_participant(account, error=None, values=None, status=200):
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        require_participant(cursor, account.id)
        can_offer = provider_kind(cursor, account.id, account.role) is not None
        own = cursor.execute(
            "SELECT id, topic, description FROM matching_requests WHERE owner_id = %s AND closed_at IS NULL",
            (account.id,),
        ).fetchone()
        offers = cursor.execute(
            f"""
            SELECT o.id, o.status, o.provider_id, o.provider_kind, r.topic,
                   CASE WHEN o.provider_kind = 'specialist' THEN a.display_name END AS specialist_name,
                   a.status = 'active' AND CASE o.provider_kind
                       WHEN 'specialist' THEN a.role = 'specialist' AND ({localities.BURGAS_PROFILE})
                       WHEN 'volunteer' THEN a.role = 'person' AND COALESCE(v.status = 'approved', false)
                   END AS available
            FROM matching_requests AS r
            JOIN matching_offers AS o ON o.request_id = r.id
            JOIN accounts AS a ON a.id = o.provider_id
            LEFT JOIN account_profiles AS p ON p.account_id = a.id
            LEFT JOIN volunteer_applications AS v ON v.account_id = a.id
            WHERE r.owner_id = %s AND (r.closed_at IS NULL OR o.status = 'accepted')
            ORDER BY o.created_at, o.id
            """,
            (account.id,),
        ).fetchall()
    return render_template(
        "matching.html", can_offer=can_offer, own=own, offers=offers, topics=TOPICS,
        therapy_topics=THERAPY_TOPICS, guidance=GUIDANCE, error=error, values=values or {},
    ), status


@routes.get("/requests")
def browse():
    account = matching_account()
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        kind = require_provider(cursor, account.id)
        entries = cursor.execute(
            """
            SELECT r.id, r.topic, r.description, o.id IS NOT NULL AS offered
            FROM matching_requests AS r
            JOIN accounts AS owner ON owner.id = r.owner_id
            LEFT JOIN matching_offers AS o ON o.request_id = r.id AND o.provider_id = %(viewer)s
            WHERE r.closed_at IS NULL AND r.owner_id <> %(viewer)s
              AND (%(kind)s = 'specialist' OR r.description IS NULL)
              AND owner.role = 'person' AND owner.status = 'active'
            ORDER BY r.created_at DESC, r.id
            """,
            {"viewer": account.id, "kind": kind},
        ).fetchall()
    return render_template("matching_requests.html", kind=kind, entries=entries, topics=TOPICS)


@routes.post("/requests")
def publish_request():
    account = auth.require_role("person")
    values = form_fields()
    try:
        fields = RequestFields.model_validate(values)
    except ValidationError:
        return render_participant(
            account, "Изберете тема, добавете описание до 1000 знака и потвърдете споделянето.",
            {"topic": values.get("topic", ""), "description": values.get("description", "")[:1000],
             "consent": values.get("consent", "")}, 400,
        )
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        require_participant(cursor, account.id)
        created = cursor.execute(
            """
            INSERT INTO matching_requests (id, owner_id, topic, description) VALUES (%s, %s, %s, %s)
            ON CONFLICT (owner_id) WHERE closed_at IS NULL DO NOTHING RETURNING id
            """,
            (uuid4(), account.id, fields.topic, fields.description),
        ).fetchone()
        if created is None:
            abort(409, "Вече имате активна заявка. Можете да я скриете, преди да публикувате нова.")
    flash("Заявката ви е видима в частния списък.", "matching")
    return redirect(url_for("matching.index"), code=303)


@routes.post("/requests/<uuid:request_id>/close")
def close_request(request_id):
    account = auth.require_role("person")
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        require_participant(cursor, account.id)
        closed = cursor.execute(
            """
            UPDATE matching_requests SET closed_at = clock_timestamp(), description = NULL
            WHERE id = %s AND owner_id = %s AND closed_at IS NULL RETURNING id
            """,
            (request_id, account.id),
        ).fetchone()
        if closed is None:
            abort(404)
    flash("Заявката е скрита и описанието е изтрито.", "matching")
    return redirect(url_for("matching.index"), code=303)


@routes.post("/requests/<uuid:request_id>/offers")
def send_offer(request_id):
    account = matching_account()
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        kind = require_provider(cursor, account.id)
        target = cursor.execute(
            """
            SELECT r.id FROM matching_requests AS r JOIN accounts AS owner ON owner.id = r.owner_id
            WHERE r.id = %s AND r.closed_at IS NULL AND r.owner_id <> %s
              AND (%s = 'specialist' OR r.description IS NULL)
              AND owner.role = 'person' AND owner.status = 'active'
            FOR SHARE OF r, owner
            """,
            (request_id, account.id, kind),
        ).fetchone()
        if target is None:
            abort(404)
        sent = cursor.execute(
            """
            INSERT INTO matching_offers (id, request_id, provider_id, provider_kind)
            VALUES (%s, %s, %s, %s) ON CONFLICT (request_id, provider_id) DO NOTHING RETURNING id
            """,
            (uuid4(), request_id, account.id, kind),
        ).fetchone()
        if sent is None:
            abort(409, "Вече сте изпратили предложение по тази заявка.")
    flash("Предложението ви е изпратено.", "matching")
    return redirect(url_for("matching.browse"), code=303)


@routes.post("/offers/<uuid:offer_id>/decision")
def decide_offer(offer_id):
    account = auth.require_role("person")
    try:
        fields = DecisionFields.model_validate(form_fields())
    except ValidationError:
        abort(400, "Изберете дали приемате предложението.")
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        require_participant(cursor, account.id)
        offer = cursor.execute(
            """
            SELECT r.closed_at, o.status, o.provider_id, o.provider_kind
            FROM matching_offers AS o JOIN matching_requests AS r ON r.id = o.request_id
            WHERE o.id = %s AND r.owner_id = %s FOR SHARE OF r
            """,
            (offer_id, account.id),
        ).fetchone()
        if offer is None:
            abort(404)
        if offer["closed_at"] is not None or offer["status"] != "pending":
            abort(409, "Това предложение вече е обработено или заявката е скрита.")
        accepted = fields.decision == "accept"
        if accepted:
            provider_id = offer["provider_id"]
            kind = provider_kind(cursor, provider_id, active_role(cursor, provider_id))
            if kind != offer["provider_kind"]:
                abort(409, "Предложението вече е недостъпно.")
        updated = cursor.execute(
            "UPDATE matching_offers SET status = %s WHERE id = %s AND status = 'pending' RETURNING id",
            ("accepted" if accepted else "declined", offer_id),
        ).fetchone()
        if updated is None:
            abort(409, "Вече отговорихте на това предложение.")
    flash("Предложението е прието." if accepted else "Предложението е отклонено.", "matching")
    return redirect(url_for("matching.index", _anchor="matching-offers"), code=303)
