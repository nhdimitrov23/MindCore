from typing import Literal

from flask import Flask, render_template
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = Flask(__name__)


@app.get("/")
def home() -> str:
    return render_template("index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return HealthResponse().model_dump()
