"""Private booking conversations and psychology student volunteer applications."""

from typing import Annotated, Literal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError

from backend import auth, db

routes = Blueprint("community", __name__)
booking_id_type = TypeAdapter(Annotated[int, Field(ge=1, le=2**63 - 1)])
CHAT_ROLES = {"person", "specialist"}


class MessageFields(BaseModel):
    body: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=2000,
            pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+$",
        ),
    ]


class VolunteerListingFields(BaseModel):
    listed: Literal["yes", "no"]


def get_threads(cursor, account_id, booking_id=None):
    # Reading the details locks the viewer and booking through the message query or insert.
    lock = "FOR SHARE OF b, s, viewer" if booking_id is not None else ""
    return cursor.execute(
        f"""
        SELECT b.id, s.starts_at, s.cancelled_at, counterpart.display_name AS counterpart
        FROM bookings AS b
        JOIN slots AS s ON s.id = b.slot_id
        JOIN accounts AS viewer ON viewer.id = %(account_id)s AND viewer.status = 'active'
        JOIN accounts AS counterpart
          ON counterpart.id = CASE
            WHEN viewer.role = 'person' THEN s.specialist_id ELSE b.person_id END
        WHERE ((viewer.role = 'person' AND b.person_id = viewer.id)
            OR (viewer.role = 'specialist' AND s.specialist_id = viewer.id))
          AND (%(booking_id)s::bigint IS NULL OR b.id = %(booking_id)s)
        ORDER BY s.starts_at DESC, b.id DESC
        {lock}
        """,
        {"account_id": account_id, "booking_id": booking_id},
    )


def chat_account():
    account = auth.current_account()
    if account is None:
        if request.method == "POST":
            abort(401, "Влезте в профила си, за да продължите.")
        return None
    if account.status != "active" or account.role not in CHAT_ROLES:
        abort(403, "Профилът ви няма достъп до разговорите по резервации.")
    return account


@routes.get("/chat")
def chat_list():
    account = chat_account()
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        threads = get_threads(cursor, account.id).fetchall()
    return render_template("chat_list.html", threads=threads)


@routes.route("/chat/<int:booking_id>", methods=["GET", "POST"])
def chat(booking_id):
    account = chat_account()
    if account is None:
        return redirect(url_for("auth.login"), code=303)
    try:
        booking_id_type.validate_python(booking_id)
    except ValidationError:
        abort(404)

    body, error = "", None
    with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        thread = get_threads(cursor, account.id, booking_id).fetchone()
        if thread is None:
            abort(404)
        if request.method == "POST":
            body = request.form.get("body", "")
            try:
                fields = MessageFields(body=body)
            except ValidationError:
                error = "Въведете съобщение от 1 до 2000 знака без специални контролни знаци."
            else:
                message = cursor.execute(
                    """
                    INSERT INTO booking_messages (booking_id, sender_id, body)
                    VALUES (%s, %s, %s)
                    RETURNING id
                    """,
                    (booking_id, account.id, fields.body),
                ).fetchone()
                return redirect(
                    url_for("community.chat", booking_id=booking_id, _anchor=f"message-{message['id']}"),
                    code=303,
                )
        messages = cursor.execute(
            """
            SELECT m.id, m.sender_id, m.body, m.created_at, sender.display_name AS sender
            FROM booking_messages AS m
            JOIN accounts AS sender ON sender.id = m.sender_id
            WHERE m.booking_id = %s
            ORDER BY m.id
            """,
            (booking_id,),
        ).fetchall()
    return render_template(
        "chat.html", account=account, thread=thread, messages=messages, body=body[:2000], error=error
    ), 400 if error else 200


def render_volunteer(account, eligible, error=None, university="", study_year=""):
    application = None
    if eligible:
        with db.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            application = cursor.execute(
                "SELECT university, study_year, status, listed FROM volunteer_applications WHERE account_id = %s",
                (account.id,),
            ).fetchone()
    return render_template(
        "volunteer.html",
        account=account,
        eligible=eligible,
        application=application,
        error=error,
        university=university,
        study_year=study_year,
    ), 400 if error else 200


@routes.route("/volunteer", methods=["GET", "POST"])
def volunteer():
    account = auth.current_account()
    eligible = account is not None and account.role == "person" and account.status == "active"
    if request.method != "POST":
        return render_volunteer(account, eligible)

    if account is None:
        abort(401, "Влезте в профила си, за да кандидатствате.")
    if not eligible:
        abort(403, "Кандидатстването е достъпно с активен профил на участник.")
    university, study_year = request.form.get("university", ""), request.form.get("study_year", "")
    try:
        fields = auth.VolunteerFields(university=university, study_year=study_year)
    except ValidationError:
        return render_volunteer(
            account, eligible, "Въведете университет и курс от 1 до 6.",
            university=university[:120], study_year=study_year[:16],
        )

    with db.connect() as connection:
        owner = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active' FOR SHARE",
            (account.id,),
        ).fetchone()
        if owner is None:
            abort(403, "Кандидатстването е достъпно с активен профил на участник.")
        connection.execute(
            """
            INSERT INTO volunteer_applications (account_id, university, study_year)
            VALUES (%s, %s, %s)
            ON CONFLICT (account_id) DO NOTHING
            """,
            (account.id, fields.university, fields.study_year),
        )
    return redirect(url_for("community.volunteer", _anchor="application-heading"), code=303)


@routes.post("/volunteer/listing")
def volunteer_listing():
    account = auth.require_role("person")
    try:
        fields = VolunteerListingFields.model_validate(request.form.to_dict())
    except ValidationError:
        abort(400, "Изберете видимост на профила.")
    with db.connect() as connection:
        owner = connection.execute(
            "SELECT id FROM accounts WHERE id = %s AND role = 'person' AND status = 'active' FOR SHARE",
            (account.id,),
        ).fetchone()
        updated = owner and connection.execute(
            """
            UPDATE volunteer_applications SET listed = %s
            WHERE account_id = %s AND status = 'approved' RETURNING id
            """,
            (fields.listed == "yes", account.id),
        ).fetchone()
        if not updated:
            abort(403, "Публичният профил е достъпен след одобрение на кандидатурата.")
    flash("Видимостта е обновена.", "volunteer_success")
    return redirect(url_for("community.volunteer", _anchor="volunteer-listing"), code=303)
