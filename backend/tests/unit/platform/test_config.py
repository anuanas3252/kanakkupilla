"""Unit tests for platform/config: settings, secret files, and the SR-10 rule."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy.engine import make_url

from kanakku.platform.config import (
    SECRET_FIELDS,
    ConfigError,
    Settings,
    database_url,
    load_settings,
    require_app_key,
)

BASE_ENV = {
    "KANAKKU_ENVIRONMENT": "test",
    "KANAKKU_PUBLIC_ORIGIN": "https://kanakku.localhost",
    "KANAKKU_DB_HOST": "db",
    "KANAKKU_DB_USER": "kanakku_api",
}
PASSWORD = "Zq7-VkxRw-hunter-2"
APP_KEY = "1:AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="


def assert_no_trace(text: str, secret: str) -> None:
    """Fail if `text` holds the secret or a fragment of it.

    Pydantic cuts long values in an error message, so a leak shows only the ends.
    """
    for fragment in (secret, secret[:6], secret[-6:]):
        assert fragment not in text


def secrets_dir_with_password(tmp_path: Path, password: str = PASSWORD) -> Path:
    (tmp_path / "kanakku_db_password").write_text(password)
    return tmp_path


def loaded(tmp_path: Path, **overrides: str) -> Settings:
    secrets_dir = secrets_dir_with_password(tmp_path)
    return load_settings(secrets_dir=secrets_dir, environ={**BASE_ENV, **overrides})


# --- Loading and secret files -----------------------------------------------------


def test_loads_password_from_secret_file(tmp_path):
    (tmp_path / "kanakku_db_password").write_text("s3cret")
    s = load_settings(secrets_dir=tmp_path, environ=BASE_ENV)
    assert s.db_password.get_secret_value() == "s3cret"
    assert "s3cret" not in repr(s)


def test_loads_non_secret_values_from_the_environment(tmp_path):
    s = loaded(tmp_path)
    assert s.environment == "test"
    assert s.public_origin == "https://kanakku.localhost"
    assert s.db_host == "db"
    assert s.db_user == "kanakku_api"


def test_defaults(tmp_path):
    s = loaded(tmp_path)
    assert s.db_port == 5432
    assert s.db_name == "kanakku"
    assert s.app_encryption_key is None
    assert s.session_idle_minutes == 30
    assert s.session_absolute_hours == 12
    assert s.statement_timeout_ms == 5000
    assert s.alembic_dir == Path("/app/alembic")


def test_environment_overrides_defaults_and_parses_types(tmp_path):
    s = loaded(
        tmp_path,
        KANAKKU_DB_PORT="6432",
        KANAKKU_DB_NAME="other",
        KANAKKU_SESSION_IDLE_MINUTES="45",
        KANAKKU_SESSION_ABSOLUTE_HOURS="24",
        KANAKKU_STATEMENT_TIMEOUT_MS="3000",
        KANAKKU_ALEMBIC_DIR="/srv/alembic",
    )
    assert s.db_port == 6432
    assert s.db_name == "other"
    assert s.session_idle_minutes == 45
    assert s.session_absolute_hours == 24
    assert s.statement_timeout_ms == 3000
    assert s.alembic_dir == Path("/srv/alembic")


def test_app_key_file_is_read_and_trailing_newline_is_stripped(tmp_path):
    secrets_dir = secrets_dir_with_password(tmp_path)
    (secrets_dir / "kanakku_app_encryption_key").write_text(f"{APP_KEY}\n")
    s = load_settings(secrets_dir=secrets_dir, environ=BASE_ENV)
    assert s.app_encryption_key is not None
    assert s.app_encryption_key.get_secret_value() == APP_KEY
    assert APP_KEY not in repr(s)


def test_missing_password_file_is_a_validation_error(tmp_path):
    with pytest.raises(ValidationError, match="db_password"):
        load_settings(secrets_dir=tmp_path, environ=BASE_ENV)


def test_unrelated_kanakku_variables_are_ignored(tmp_path):
    # Compose passes KANAKKU_BIND_ADDRESS and KANAKKU_HOSTNAME to every container.
    s = loaded(
        tmp_path, KANAKKU_BIND_ADDRESS="127.0.0.1", KANAKKU_HOSTNAME="kanakku.localhost"
    )
    assert s.db_host == "db"


def test_variable_names_match_case_insensitively(tmp_path):
    secrets_dir = secrets_dir_with_password(tmp_path)
    env = {k.lower(): v for k, v in BASE_ENV.items()}
    assert load_settings(secrets_dir=secrets_dir, environ=env).db_host == "db"


def test_secret_files_are_read_from_run_secrets_by_default():
    assert Settings.model_config.get("secrets_dir") == "/run/secrets"
    assert Settings.model_config.get("env_prefix") == "KANAKKU_"


# --- SR-10: secrets never come from the environment -------------------------------


def test_secret_in_environment_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="KANAKKU_DB_PASSWORD"):
        load_settings(
            secrets_dir=tmp_path, environ={**BASE_ENV, "KANAKKU_DB_PASSWORD": "x"}
        )


@pytest.mark.parametrize("field", sorted(SECRET_FIELDS))
@pytest.mark.parametrize("case", [str.upper, str.lower])
def test_every_secret_field_is_refused_in_any_case(tmp_path, field, case):
    secrets_dir = secrets_dir_with_password(tmp_path)
    leaked = "leaked-value-4711"
    name = case(f"KANAKKU_{field}")
    with pytest.raises(ConfigError, match=f"KANAKKU_{field.upper()}") as caught:
        load_settings(secrets_dir=secrets_dir, environ={**BASE_ENV, name: leaked})
    assert leaked not in str(caught.value)
    assert leaked not in repr(caught.value)


def test_secret_in_environment_is_refused_even_when_empty_or_when_a_file_exists(
    tmp_path,
):
    secrets_dir = secrets_dir_with_password(tmp_path)
    with pytest.raises(ConfigError, match="KANAKKU_DB_PASSWORD"):
        load_settings(
            secrets_dir=secrets_dir, environ={**BASE_ENV, "KANAKKU_DB_PASSWORD": ""}
        )


def test_refusal_names_every_offending_variable(tmp_path):
    env = {**BASE_ENV, "KANAKKU_DB_PASSWORD": "a", "KANAKKU_APP_ENCRYPTION_KEY": "b"}
    with pytest.raises(ConfigError) as caught:
        load_settings(secrets_dir=tmp_path, environ=env)
    assert "KANAKKU_DB_PASSWORD" in str(caught.value)
    assert "KANAKKU_APP_ENCRYPTION_KEY" in str(caught.value)


def test_process_environment_secret_is_refused(tmp_path, monkeypatch):
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("KANAKKU_APP_ENCRYPTION_KEY", "leaked-key-4711")
    with pytest.raises(ConfigError, match="KANAKKU_APP_ENCRYPTION_KEY"):
        load_settings(secrets_dir=secrets_dir_with_password(tmp_path))


def test_process_environment_is_used_only_when_no_environ_is_given(
    tmp_path, monkeypatch
):
    secrets_dir = secrets_dir_with_password(tmp_path)
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("KANAKKU_DB_HOST", "from-process")
    assert load_settings(secrets_dir=secrets_dir).db_host == "from-process"
    assert load_settings(secrets_dir=secrets_dir, environ=BASE_ENV).db_host == "db"


def test_settings_never_read_secrets_from_the_process_environment(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("KANAKKU_DB_PASSWORD", "from-process-env")
    with pytest.raises(ValidationError, match="db_password"):
        Settings(
            environment="test",
            public_origin="https://kanakku.localhost",
            db_host="db",
            db_user="kanakku_api",
            _secrets_dir=tmp_path,
        )


def test_secret_fields_cover_every_secret_typed_field():
    secret_typed = {
        name
        for name, field in Settings.model_fields.items()
        if field.annotation in (SecretStr, SecretStr | None)
    }
    assert secret_typed == set(SECRET_FIELDS)


# --- Secret values never leak -----------------------------------------------------


def test_secret_values_are_absent_from_repr_and_str(tmp_path):
    secrets_dir = secrets_dir_with_password(tmp_path)
    (secrets_dir / "kanakku_app_encryption_key").write_text(APP_KEY)
    s = load_settings(secrets_dir=secrets_dir, environ=BASE_ENV)
    for text in (repr(s), str(s), s.model_dump_json(), str(s.model_dump())):
        assert_no_trace(text, PASSWORD)
        assert_no_trace(text, APP_KEY)


def test_secret_values_are_absent_from_validation_errors(tmp_path):
    # A missing field makes pydantic echo the whole input mapping, which holds the
    # secret file contents. hide_input_in_errors keeps them out of the message.
    secrets_dir = secrets_dir_with_password(tmp_path)
    (secrets_dir / "kanakku_app_encryption_key").write_text(APP_KEY)
    env = {k: v for k, v in BASE_ENV.items() if k != "KANAKKU_DB_USER"}
    with pytest.raises(ValidationError, match="db_user") as caught:
        load_settings(secrets_dir=secrets_dir, environ=env)
    for text in (str(caught.value), repr(caught.value)):
        assert_no_trace(text, PASSWORD)
        assert_no_trace(text, APP_KEY)


def test_settings_are_frozen(tmp_path):
    s = loaded(tmp_path)
    with pytest.raises(ValidationError):
        s.db_host = "elsewhere"  # type: ignore[misc]


# --- public_origin ----------------------------------------------------------------


def test_public_origin_must_be_https_origin_without_path(tmp_path):
    (tmp_path / "kanakku_db_password").write_text("x")
    with pytest.raises(ValidationError):
        load_settings(
            secrets_dir=tmp_path,
            environ={
                **BASE_ENV,
                "KANAKKU_PUBLIC_ORIGIN": "https://kanakku.localhost/app",
            },
        )


@pytest.mark.parametrize(
    "origin",
    [
        "https://kanakku.localhost",
        "https://kanakku.test",
        "https://kanakku.localhost:9443",
        "https://127.0.0.1:9443",
        "https://dev.kanakku.example.com",
        "https://localhost:65535",
    ],
)
def test_public_origin_accepts_https_host_with_optional_port(tmp_path, origin):
    assert loaded(tmp_path, KANAKKU_PUBLIC_ORIGIN=origin).public_origin == origin


@pytest.mark.parametrize(
    "origin",
    [
        "http://kanakku.localhost",
        "kanakku.localhost",
        "//kanakku.localhost",
        "https://",
        "https://kanakku.localhost/",
        "https://kanakku.localhost/app",
        "https://kanakku.localhost:9443/app",
        "https://kanakku.localhost?x=1",
        "https://kanakku.localhost#top",
        "https://user@kanakku.localhost",
        "https://user:pw@kanakku.localhost",
        "https://Kanakku.localhost",
        "https://kanakku.localhost:",
        "https://kanakku.localhost:0",
        "https://kanakku.localhost:00",
        # A leading zero never equals the Origin header a browser sends.
        "https://kanakku.localhost:09443",
        "https://kanakku.localhost:08080",
        "https://kanakku.localhost:65536",
        "https://kanakku.localhost:port",
        # An explicit default port never equals the Origin header a browser sends.
        "https://kanakku.localhost:443",
        "https://kanakku..localhost",
        "https://.kanakku.localhost",
        "https://kanakku.localhost.",
        "https://-kanakku.localhost",
        "https://kanakku localhost",
        "https://kanakku.localhost\n",
        " https://kanakku.localhost",
        "https://[::1]",
        "",
    ],
)
def test_public_origin_rejects_everything_else(tmp_path, origin):
    secrets_dir = secrets_dir_with_password(tmp_path)
    with pytest.raises(ValidationError, match="public_origin"):
        load_settings(
            secrets_dir=secrets_dir,
            environ={**BASE_ENV, "KANAKKU_PUBLIC_ORIGIN": origin},
        )


# --- Bounds -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "ok"), [("4", False), ("5", True), ("1440", True), ("1441", False)]
)
def test_session_idle_minutes_bounds(tmp_path, value, ok):
    if ok:
        assert loaded(
            tmp_path, KANAKKU_SESSION_IDLE_MINUTES=value
        ).session_idle_minutes == int(value)
    else:
        with pytest.raises(ValidationError, match="session_idle_minutes"):
            loaded(tmp_path, KANAKKU_SESSION_IDLE_MINUTES=value)


@pytest.mark.parametrize(
    ("value", "ok"), [("0", False), ("1", True), ("168", True), ("169", False)]
)
def test_session_absolute_hours_bounds(tmp_path, value, ok):
    if ok:
        s = loaded(tmp_path, KANAKKU_SESSION_ABSOLUTE_HOURS=value)
        assert s.session_absolute_hours == int(value)
    else:
        with pytest.raises(ValidationError, match="session_absolute_hours"):
            loaded(tmp_path, KANAKKU_SESSION_ABSOLUTE_HOURS=value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("KANAKKU_ENVIRONMENT", "staging"),
        ("KANAKKU_DB_PORT", "0"),
        ("KANAKKU_DB_PORT", "65536"),
        ("KANAKKU_DB_PORT", "five"),
        # Zero would disable the statement timeout.
        ("KANAKKU_STATEMENT_TIMEOUT_MS", "0"),
        ("KANAKKU_STATEMENT_TIMEOUT_MS", "-1"),
    ],
)
def test_other_fields_reject_bad_values(tmp_path, name, value):
    with pytest.raises(ValidationError):
        loaded(tmp_path, **{name: value})


# --- database_url -----------------------------------------------------------------


def test_database_url_uses_the_psycopg_driver(tmp_path):
    url = database_url(
        loaded(tmp_path, KANAKKU_DB_PORT="6432", KANAKKU_DB_NAME="other")
    )
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db"
    assert url.port == 6432
    assert url.database == "other"
    assert url.username == "kanakku_api"
    assert url.password == PASSWORD


def test_database_url_keeps_awkward_passwords_intact_and_hides_them_when_printed(
    tmp_path,
):
    awkward = "p@ss:w/rd#?%20&=+ x"
    secrets_dir = secrets_dir_with_password(tmp_path, awkward)
    url = database_url(load_settings(secrets_dir=secrets_dir, environ=BASE_ENV))
    assert url.password == awkward
    assert awkward not in str(url)
    assert awkward not in repr(url)
    rendered = url.render_as_string(hide_password=False)
    assert make_url(rendered).password == awkward


# --- Blank secret files ----------------------------------------------------------

BLANK_CONTENTS = ["", "\n", "  ", "  \n", "\t \r\n \n"]


@pytest.mark.parametrize("content", BLANK_CONTENTS)
def test_blank_password_file_is_refused(tmp_path, content):
    secrets_dir = secrets_dir_with_password(tmp_path, content)
    with pytest.raises(ValidationError, match="db_password") as caught:
        load_settings(secrets_dir=secrets_dir, environ=BASE_ENV)
    # hide_input_in_errors keeps the file content out of the message.
    for text in (str(caught.value), repr(caught.value)):
        assert "db_password" in text
        assert "input_value" not in text


@pytest.mark.parametrize("content", BLANK_CONTENTS)
def test_blank_password_is_refused_when_passed_directly(tmp_path, content):
    with pytest.raises(ValidationError, match="db_password"):
        Settings(
            environment="test",
            public_origin="https://kanakku.localhost",
            db_host="db",
            db_user="kanakku_api",
            db_password=SecretStr(content),
            _secrets_dir=tmp_path,
        )


def test_password_with_inner_or_outer_whitespace_is_kept(tmp_path):
    secrets_dir = secrets_dir_with_password(tmp_path, "  pass word \n")
    s = load_settings(secrets_dir=secrets_dir, environ=BASE_ENV)
    assert s.db_password.get_secret_value() == "pass word"


@pytest.mark.parametrize("content", BLANK_CONTENTS)
def test_blank_app_key_file_counts_as_missing(tmp_path, content):
    secrets_dir = secrets_dir_with_password(tmp_path)
    (secrets_dir / "kanakku_app_encryption_key").write_text(content)
    s = load_settings(secrets_dir=secrets_dir, environ=BASE_ENV)
    assert s.app_encryption_key is None
    with pytest.raises(ConfigError, match="app_encryption_key is required") as caught:
        require_app_key(s)
    assert str(caught.value) == "app_encryption_key is required"


@pytest.mark.parametrize("content", ["", "  ", "\n"])
def test_require_app_key_refuses_a_blank_key_even_if_it_reaches_settings(content):
    # Settings.model_construct skips validation, so require_app_key checks again.
    s = Settings.model_construct(app_encryption_key=SecretStr(content))
    with pytest.raises(ConfigError, match="app_encryption_key is required"):
        require_app_key(s)


# --- require_app_key --------------------------------------------------------------


def test_require_app_key_raises_when_the_key_is_missing(tmp_path):
    s = loaded(tmp_path)
    assert s.app_encryption_key is None
    with pytest.raises(ConfigError, match="app_encryption_key is required"):
        require_app_key(s)


def test_require_app_key_returns_the_secret_when_present(tmp_path):
    secrets_dir = secrets_dir_with_password(tmp_path)
    (secrets_dir / "kanakku_app_encryption_key").write_text(APP_KEY)
    key = require_app_key(load_settings(secrets_dir=secrets_dir, environ=BASE_ENV))
    assert isinstance(key, SecretStr)
    assert key.get_secret_value() == APP_KEY
