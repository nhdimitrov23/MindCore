from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from .reverse_test import ReverseTestRequest, ReverseTestResponse, evaluate_offer


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(title="Fine Print API")


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post("/reverse-test", response_model=ReverseTestResponse)
def reverse_test(request: ReverseTestRequest) -> ReverseTestResponse:
    return evaluate_offer(request)
