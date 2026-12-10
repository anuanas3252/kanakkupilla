"""The API process (ARCHITECTURE 6.5): the FastAPI app with the module routers.

uvicorn builds it with `uvicorn --factory kanakku.entrypoints.api:build_app`. Run
uvicorn without its own logging set-up (`log_config=None`, or in the image the
no-handlers file `--log-config /app/uvicorn-log.json`): `build_app` configures logging
itself and sends uvicorn's loggers through the JSON handler, so every line follows the
field allowlist (SR-20). uvicorn's default config would install plain-text handlers
that write the access line with the client address and the query string.

`build_app` wires, once per process:

- the kanakku_api engine (pool of 10, `application_name` `kanakku-api`, and a 3-second
  connect timeout so a host that drops packets cannot hold a request or the readiness
  probe until the operating system gives up), and the units of work on it;
- the sealer from the app key (`require_app_key`: no key, no start), and the subkeys
  `derive_key(app_key, b"csrf")` and `derive_key(app_key, b"login-fingerprint")`;
- the security gate on every router except the health routes, and the identity
  dependencies, both on `app.state`;
- `GET /health/ready`, public and outside the gate, with the migration head read once
  from `alembic_dir` at start-up.

Nothing connects to the database while the app is built. The app reads neither the
client address nor the request scheme: the gate compares `Origin` with the configured
public origin, and the session cookie is always `Secure`. So uvicorn's proxy-header
trust stays at its default, and the app answers a slash variant with 404 rather than a
redirect built from the scheme it sees (`create_app`).
"""

import logging
from collections.abc import Sequence
from datetime import timedelta
from typing import Final

from fastapi import APIRouter, Depends, FastAPI

from kanakku.kernel.clock import Clock, SystemClock
from kanakku.modules.identity.deps import IdentityDeps
from kanakku.modules.identity.router import router as identity_router
from kanakku.platform.config import (
    Settings,
    database_url,
    load_settings,
    require_app_key,
)
from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.maintenance import alembic_head
from kanakku.platform.db.uow import make_uow_factory
from kanakku.platform.security.crypto import derive_key, sealer_from_secret
from kanakku.platform.security.csrf import derive_csrf_key
from kanakku.platform.telemetry.logging import configure_logging
from kanakku.platform.web.app import create_app
from kanakku.platform.web.gate import GateConfig, maintenance_flag, security_gate
from kanakku.platform.web.health import build_ready_router

SERVICE: Final = "api"
APPLICATION_NAME: Final = "kanakku-api"
API_POOL_SIZE: Final = 10
CONNECT_TIMEOUT_S: Final = 3
FINGERPRINT_KEY_PURPOSE: Final = b"login-fingerprint"
SERVER_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")


def _route_server_logs_to_root() -> None:
    """Drop the handlers of uvicorn's loggers and let their records reach the root.

    uvicorn sets up its logging before it calls the factory, so this runs after it.
    The formatter writes the record's format string as the event and never its
    arguments, so an access line carries no address, path, or query.
    """
    for name in SERVER_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


def build_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    extra_routers: Sequence[APIRouter] = (),
) -> FastAPI:
    """Build the API app. With no settings, read them from the environment and secrets.

    `extra_routers` are included behind the gate like the module routers; tests use
    them to add probe routes. Raise `ConfigError` when the app key is missing.
    """
    configure_logging(service=SERVICE)
    _route_server_logs_to_root()
    settings = load_settings() if settings is None else settings
    sealer = sealer_from_secret(require_app_key(settings))
    clock = SystemClock() if clock is None else clock

    url = database_url(settings).update_query_dict(
        {"connect_timeout": str(CONNECT_TIMEOUT_S)}
    )
    engine = create_db_engine(
        url, pool_size=API_POOL_SIZE, application_name=APPLICATION_NAME
    )
    uow = make_uow_factory(engine, statement_timeout_ms=settings.statement_timeout_ms)
    master_key = sealer.master_key()
    csrf_key = derive_csrf_key(master_key)
    session_idle = timedelta(minutes=settings.session_idle_minutes)

    app = create_app(
        service=SERVICE,
        routers=[identity_router, *extra_routers],
        dependencies=[Depends(security_gate)],
        public_routers=[
            build_ready_router(
                engine=engine, expected_head=alembic_head(settings.alembic_dir)
            )
        ],
    )
    app.state.engine = engine
    app.state.gate = GateConfig(
        public_origin=settings.public_origin,
        csrf_key=csrf_key,
        session_idle=session_idle,
        uow=uow,
        clock=clock,
        maintenance=maintenance_flag(uow),
    )
    app.state.identity = IdentityDeps(
        uow=uow,
        clock=clock,
        sealer=sealer,
        csrf_key=csrf_key,
        session_idle=session_idle,
        session_absolute=timedelta(hours=settings.session_absolute_hours),
        fingerprint_key=derive_key(master_key, FINGERPRINT_KEY_PURPOSE),
    )
    return app
