"""The SQLAlchemy engine factory for every process that uses a connection pool."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL


def create_db_engine(url: URL, *, pool_size: int, application_name: str) -> Engine:
    """Return a pooled engine for `url`.

    `pool_pre_ping` tests each connection on checkout and replaces one that the server
    closed, for example after a PostgreSQL restart. `application_name` shows in
    `pg_stat_activity`, so a session can be traced to its process. `hide_parameters`
    keeps bound values, which may be money or payees, out of SQLAlchemy's log lines and
    exception messages (SR-20).
    """
    return create_engine(
        url,
        pool_size=pool_size,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"application_name": application_name},
    )
