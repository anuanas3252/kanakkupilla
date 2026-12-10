"""Alembic environment: migrate online as kanakku_migrator (ARCHITECTURE 7.9).

The URL is `config.attributes["url"]` when the caller passes one (the integration
harness does), and otherwise comes from the settings, with the password from
/run/secrets (SR-10). Each migration runs in its own transaction, so a failed migration
leaves the database at the previous revision.

Offline mode (`alembic upgrade --sql`) is not supported. env.py refuses it instead of
connecting to a database the caller did not expect.
"""

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL, make_url

from kanakku.platform.config import database_url, load_settings

APPLICATION_NAME = "kanakku-migrate"


def _database_url() -> URL:
    given = context.config.attributes.get("url")
    if given is None:
        return database_url(load_settings())
    return make_url(given)


def run_migrations_online() -> None:
    engine = create_engine(
        _database_url(),
        poolclass=pool.NullPool,
        hide_parameters=True,
        connect_args={"application_name": APPLICATION_NAME},
    )
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                transaction_per_migration=True,
                version_table_schema="public",
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    message = "offline migrations (--sql) are not supported; run them online"
    raise RuntimeError(message)

run_migrations_online()
