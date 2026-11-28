import os
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = FastAPI(title="Dead Air")
frontend_origin = os.environ.get("FRONTEND_ORIGIN") or "http://127.0.0.1:3000"

app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin],
    allow_methods=["GET"],
)


@app.get("/health")
def health() -> HealthResponse:
    return HealthResponse()
