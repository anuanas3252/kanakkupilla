"""Settings and secrets (ARCHITECTURE 11.5, SR-10).

Non-secret settings come from `KANAKKU_*` environment variables. Secrets come only
from files under `/run/secrets`, named like the field with the prefix:
`kanakku_db_password` and `kanakku_app_encryption_key`. `load_settings` is the one
place that reads the environment, and it refuses a secret found there. `Settings` has
no environment source of its own, so building it directly never picks up a secret
from the process environment either.

Nothing here puts a secret value into a repr, a string, or an error message.
Pydantic hides the input of validation errors (`hide_input_in_errors`), because the
input holds the secret file contents. That protects `str()` and `repr()` only:
`ValidationError.errors()` still carries the raw input, so never log it (SR-20).

A blank secret file is not a secret. A blank `db_password` fails validation, and a
blank `app_encryption_key` counts as missing.
"""

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)
from sqlalchemy.engine import URL

ENV_PREFIX: Final = "KANAKKU_"
SECRETS_DIR: Final = "/run/secrets"
SECRET_FIELDS: Final = frozenset({"db_password", "app_encryption_key"})

_HTTPS: Final = "https://"
_DNS_LABEL: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PORT: Final = re.compile(r"[1-9][0-9]{0,4}")  # no leading zero
_MAX_PORT: Final = 65535
_DEFAULT_HTTPS_PORT: Final = 443


class ConfigError(Exception):
    """The configuration is unusable. The message never holds a secret value."""


def _is_https_origin(value: str) -> bool:
    """Whether `value` is `https://host[:port]`, as a browser sends it in `Origin`.

    The gate compares the `Origin` header to this value as a string. So the value
    must be the serialised origin: lowercase, no path, no userinfo, and no explicit
    default port.
    """
    if not value.startswith(_HTTPS):
        return False
    host, has_port, port = value.removeprefix(_HTTPS).partition(":")
    if not all(_DNS_LABEL.fullmatch(label) for label in host.split(".")):
        return False
    if not has_port:
        return True
    return (
        _PORT.fullmatch(port) is not None
        and int(port) <= _MAX_PORT
        and int(port) != _DEFAULT_HTTPS_PORT
    )


def _is_blank(secret: SecretStr) -> bool:
    return not secret.get_secret_value().strip()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        secrets_dir=SECRETS_DIR,
        frozen=True,
        hide_input_in_errors=True,
    )

    environment: Literal["dev", "test", "prod"]
    public_origin: str
    db_host: str
    db_port: int = Field(default=5432, ge=1, le=_MAX_PORT)
    db_name: str = "kanakku"
    db_user: str
    db_password: SecretStr
    app_encryption_key: SecretStr | None = None
    session_idle_minutes: int = Field(default=30, ge=5, le=1440)
    session_absolute_hours: int = Field(default=12, ge=1, le=168)
    # Zero would turn the timeout off.
    statement_timeout_ms: int = Field(default=5000, gt=0)
    alembic_dir: Path = Path("/app/alembic")

    @field_validator("db_password")
    @classmethod
    def _db_password_is_not_blank(cls, value: SecretStr) -> SecretStr:
        if _is_blank(value):
            message = "db_password must not be blank"
            raise ValueError(message)
        return value

    @field_validator("app_encryption_key")
    @classmethod
    def _blank_app_key_is_missing(cls, value: SecretStr | None) -> SecretStr | None:
        return None if value is not None and _is_blank(value) else value

    @field_validator("public_origin")
    @classmethod
    def _public_origin_is_an_https_origin(cls, value: str) -> str:
        if not _is_https_origin(value):
            message = (
                "public_origin must be https://host[:port] in lowercase, with no path"
            )
            raise ValueError(message)
        return value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # No environment source and no dotenv source (SR-10). `load_settings` reads the
        # environment and passes the non-secret values in as arguments.
        return (init_settings, file_secret_settings)


def load_settings(
    *, secrets_dir: Path | None = None, environ: Mapping[str, str] | None = None
) -> Settings:
    """Build `Settings` from `environ` (default: process environment) and secret files.

    Raises `ConfigError` when `environ` sets a secret field. Raises pydantic's
    `ValidationError` for a missing or invalid value.
    """
    env = os.environ if environ is None else environ
    variables = {ENV_PREFIX + name.upper(): name for name in Settings.model_fields}
    values: dict[str, Any] = {}
    refused: set[str] = set()
    for key, value in env.items():
        field = variables.get(key.upper())
        if field is None:
            continue
        if field in SECRET_FIELDS:
            refused.add(key.upper())
        else:
            values[field] = value
    if refused:
        names = ", ".join(sorted(refused))
        message = (
            f"secrets must not be set in the environment ({names}); "
            f"use files in {SECRETS_DIR}"
        )
        raise ConfigError(message)
    return Settings(_secrets_dir=secrets_dir, **values)


def require_app_key(settings: Settings) -> SecretStr:
    """Return the app encryption key. Raise `ConfigError` if missing or blank."""
    key = settings.app_encryption_key
    if key is None or _is_blank(key):
        message = "app_encryption_key is required"
        raise ConfigError(message)
    return key


def database_url(settings: Settings) -> URL:
    """The SQLAlchemy URL for the configured database, using the psycopg 3 driver."""
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )
