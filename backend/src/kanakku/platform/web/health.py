"""Health routes. Liveness says the process runs. It checks nothing else."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel


class Liveness(BaseModel):
    status: Literal["live"]


live_router = APIRouter()


@live_router.get("/health/live", operation_id="getHealthLive")
async def get_health_live() -> Liveness:
    """Return 200 while the process can serve a request. It is a public route."""
    return Liveness(status="live")
