from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from app.config import Settings

API_V1_PREFIX = "/api/v1"

app = FastAPI(title=Settings().app_name)


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")
