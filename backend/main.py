import os
from typing import Literal

from flask import Flask, Response, request
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = Flask(__name__, static_folder=None)
app.config["FRONTEND_ORIGIN"] = os.environ.get("FRONTEND_ORIGIN") or "http://127.0.0.1:3000"


@app.after_request
def allow_frontend(response: Response) -> Response:
    if request.endpoint != "health":
        return response

    response.vary.add("Origin")
    frontend_origin = app.config["FRONTEND_ORIGIN"]
    if request.headers.get("Origin") != frontend_origin:
        return response

    response.headers["Access-Control-Allow-Origin"] = frontend_origin
    if request.method == "OPTIONS" and request.headers.get("Access-Control-Request-Method") == "GET":
        response.headers["Access-Control-Allow-Methods"] = "GET"
        response.headers["Access-Control-Allow-Headers"] = "Accept, Accept-Language, Content-Language, Content-Type"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return HealthResponse().model_dump()
