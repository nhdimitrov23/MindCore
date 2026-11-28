import secrets
from datetime import UTC
from typing import Literal

import psycopg
from flask import Flask, render_template
from pydantic import BaseModel
from werkzeug.exceptions import HTTPException

from backend import admin, auth, community, db, scheduling, slots


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = Flask(__name__)
app.config.update(
    SECRET_KEY=secrets.token_bytes(32),
    SESSION_COOKIE_NAME="dead_air_form",
    SESSION_COOKIE_SAMESITE="Strict",
    MAX_CONTENT_LENGTH=16 * 1024,
)
app.register_blueprint(auth.routes)
app.register_blueprint(slots.routes)
app.register_blueprint(admin.routes)
app.register_blueprint(community.routes)
app.register_blueprint(scheduling.routes)
app.add_template_global(auth.csrf_token)


@app.template_filter()
def slot_time(value):
    return value.astimezone(UTC).strftime("%d.%m.%Y, %H:%M UTC")


@app.after_request
def private_pages(response):
    if response.mimetype == "text/html":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def home() -> str:
    return render_template("index.html")


@app.get("/how-it-works")
def how_it_works() -> str:
    return render_template("how_it_works.html")


@app.get("/health")
def health() -> dict[str, str]:
    return HealthResponse().model_dump()


@app.errorhandler(HTTPException)
def http_error(error):
    default_messages = {
        404: "Страницата не е намерена.",
        405: "Това действие не е достъпно по този начин.",
        413: "Формулярът е твърде голям.",
    }
    message = error.description
    if message == type(error).description:
        message = default_messages.get(error.code, "Действието не може да бъде изпълнено.")
    response = error.get_response()
    response.set_data(render_template("error.html", code=error.code, message=message))
    return response


@app.errorhandler(psycopg.Error)
@app.errorhandler(db.DatabaseConfigurationError)
def database_unavailable(error):
    return (
        render_template(
            "error.html",
            code=503,
            message="Връзката с базата данни е временно недостъпна. Опитайте отново.",
        ),
        503,
    )
