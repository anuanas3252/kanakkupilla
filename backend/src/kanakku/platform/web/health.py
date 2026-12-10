"""Health routes. Liveness says the process runs. Readiness says it can serve.

`GET /health/live` checks nothing else. `GET /health/ready` checks the database and the
migration head, and reports maintenance mode. Both are public and carry no detail: a
failed check shows its name only, never an exception message or a connection setting.
"""

from contextlib import suppress
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from kanakku.platform.db.maintenance import maintenance_state

_MIGRATION_HEAD: Final = text("SELECT version_num FROM public.alembic_version")


class Liveness(BaseModel):
    status: Literal["live"]


class Ready(BaseModel):
    """`maintenance` is still a 200: the process serves, and the gate blocks writes."""

    status: Literal["ready", "maintenance"]


class ReadinessChecks(BaseModel):
    database: bool
    migrations: bool


class NotReady(BaseModel):
    status: Literal["not_ready"]
    checks: ReadinessChecks


live_router = APIRouter()


@live_router.get("/health/live", operation_id="getHealthLive")
async def get_health_live() -> Liveness:
    """Return 200 while the process can serve a request. It is a public route."""
    return Liveness(status="live")


@dataclass(frozen=True)
class _Probe:
    database: bool
    migrations: bool
    maintenance: bool


def _probe(engine: Engine, expected_head: str) -> _Probe:
    """Run the checks on one connection. The connection goes back to the pool on return.

    Only `DBAPIError` marks a check as failed: a bug raises and becomes a 500. The
    migration check also reads the maintenance row, which migration 0001 creates, so a
    schema without it counts as not migrated.
    """
    database = migrations = maintenance = False
    with suppress(DBAPIError), engine.connect() as conn:
        conn.execute(text("SELECT 1"))
        database = True
        if conn.scalar(_MIGRATION_HEAD) == expected_head:
            maintenance = maintenance_state(conn).enabled
            migrations = True
    return _Probe(database=database, migrations=migrations, maintenance=maintenance)


def build_ready_router(*, engine: Engine, expected_head: str) -> APIRouter:
    """Build `GET /health/ready` for `engine`, a runtime role's engine.

    The route is a plain `def`, so FastAPI runs the blocking driver call in its thread
    pool. Compute `expected_head` once at start-up with `alembic_head`.
    """
    router = APIRouter()

    @router.get(
        "/health/ready",
        operation_id="getHealthReady",
        response_model=Ready,
        responses={HTTPStatus.SERVICE_UNAVAILABLE.value: {"model": NotReady}},
    )
    def get_health_ready() -> Ready | JSONResponse:
        """Return 200 when the database answers and the migrations are current."""
        probe = _probe(engine, expected_head)
        if not (probe.database and probe.migrations):
            body = NotReady(
                status="not_ready",
                checks=ReadinessChecks(
                    database=probe.database, migrations=probe.migrations
                ),
            )
            return JSONResponse(
                body.model_dump(), status_code=HTTPStatus.SERVICE_UNAVAILABLE
            )
        return Ready(status="maintenance" if probe.maintenance else "ready")

    return router
