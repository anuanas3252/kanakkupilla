import contextvars
import json
import logging
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from kanakku.kernel.redaction import SAFE_LOG_FIELDS
from kanakku.platform.telemetry.correlation import correlation_id_var
from kanakku.platform.telemetry.logging import SafeJsonFormatter, configure_logging

ALLOWED_KEYS = {
    "ts",
    "level",
    "logger",
    "event",
    "exc_type",
    "exc_frames",
} | SAFE_LOG_FIELDS


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def last_line(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    line: dict[str, Any] = json.loads(capsys.readouterr().out.splitlines()[-1])
    return line


def test_log_drops_unknown_fields(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info(
        "auth.signin",
        extra={"payee": "ACME", "amount": "10.00", "kp_result": "failure"},
    )
    line = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert line["event"] == "auth.signin" and line["result"] == "failure"
    assert "payee" not in line and "amount" not in line


def test_log_with_args_does_not_interpolate(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("signin failed for %s", "alice")
    out = capsys.readouterr().out
    assert "alice" not in out and "signin failed for %s" in out


def test_exception_logs_type_and_frames_not_message(capsys):
    configure_logging(service="api")
    try:
        raise ValueError("amount 10.00 for payee ACME")
    except ValueError:
        logging.getLogger("t").exception("unexpected_error")
    line = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert line["exc_type"] == "ValueError" and "10.00" not in json.dumps(line)


def test_exception_message_with_a_secret_never_reaches_the_line(capsys):
    configure_logging(service="api")
    secret = "sk-live-SECRET-0123456789"  # looks like a token
    try:
        try:
            raise KeyError(secret)
        except KeyError as inner:
            outer = RuntimeError(f"upstream said {secret}")
            outer.add_note(f"note {secret}")
            raise outer from inner
    except RuntimeError:
        logging.getLogger("t").exception("unexpected_error")
    out = capsys.readouterr().out
    assert "SECRET" not in out
    assert json.loads(out.splitlines()[-1])["exc_type"] == "RuntimeError"


def test_exception_frames_are_file_line_function(capsys):
    configure_logging(service="api")

    def fail() -> None:
        raise ValueError

    try:
        fail()
    except ValueError:
        logging.getLogger("t").exception("unexpected_error")
    frames = last_line(capsys)["exc_frames"]
    assert len(frames) == 2
    for frame in frames:
        file, lineno, _function = frame.rsplit(":", 2)
        assert file.endswith("test_logging.py")
        assert lineno.isdigit()
    assert [f.rsplit(":", 1)[1] for f in frames] == [
        "test_exception_frames_are_file_line_function",
        "fail",
    ]


def test_exception_logged_with_an_exception_instance_is_also_redacted(capsys):
    configure_logging(service="api")
    try:
        raise ValueError("payee ACME")
    except ValueError as exc:
        logging.getLogger("t").error("failed", exc_info=exc)
    line = last_line(capsys)
    assert line["exc_type"] == "ValueError"
    assert "ACME" not in json.dumps(line)


def test_line_without_an_exception_has_no_exception_keys(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("plain")
    line = last_line(capsys)
    assert "exc_type" not in line and "exc_frames" not in line


def test_line_has_the_base_keys(capsys):
    configure_logging(service="worker")
    logging.getLogger("kanakku.t").warning("something.happened")
    line = last_line(capsys)
    assert line["level"] == "WARNING"
    assert line["logger"] == "kanakku.t"
    assert line["event"] == "something.happened"
    assert line["service"] == "worker"
    assert line["ts"].endswith("+00:00")


def test_line_is_one_json_object_on_one_line(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("first\nsecond")
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 1
    assert json.loads(out)["event"] == "first\nsecond"


def test_event_is_never_formatted_from_a_non_string_message(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info(ValueError("payee ACME"))
    out = capsys.readouterr().out
    assert json.loads(out)["event"] == "ValueError"
    assert "ACME" not in out


def test_log_carries_only_allowlisted_keys(capsys):
    configure_logging(service="api")
    extra = {f"kp_{field}": "v" for field in SAFE_LOG_FIELDS} | {
        "kp_payee": "ACME",
        "kp_amount": "10.00",
        "kp_token": "abc",
        "payee": "ACME",
        "amount": "10.00",
    }
    logging.getLogger("t").info("e", extra=extra)
    line = last_line(capsys)
    assert set(line) <= ALLOWED_KEYS
    for leaked in ("ACME", "10.00", "abc"):
        assert leaked not in json.dumps(line)


def test_extras_use_the_kp_prefix_and_are_written_without_it(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info(
        "e",
        extra={
            "kp_module": "identity",
            "kp_route": "/api/v1/auth/sign-in",
            "kp_method": "POST",
            "kp_status": 401,
            "kp_duration_ms": 12.5,
            "kp_result": "failure",
            "kp_error_code": "unauthenticated",
            "kp_session_id": UUID("0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"),
        },
    )
    line = last_line(capsys)
    assert line["module"] == "identity"
    assert line["route"] == "/api/v1/auth/sign-in"
    assert line["method"] == "POST"
    assert line["status"] == 401
    assert line["duration_ms"] == 12.5
    assert line["result"] == "failure"
    assert line["error_code"] == "unauthenticated"
    assert line["session_id"] == "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
    assert not any(key.startswith("kp_") for key in line)


def test_module_is_a_reserved_logrecord_attribute_so_callers_use_the_prefix():
    # This is why the prefix exists. The stdlib refuses extra={"module": ...}.
    with pytest.raises(KeyError):
        logging.getLogger("t").error("e", extra={"module": "identity"})


def test_unprefixed_safe_names_are_not_read_from_extras(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("e", extra={"route": "/x", "result": "ok"})
    line = last_line(capsys)
    assert "route" not in line and "result" not in line


def test_extra_values_that_are_not_plain_data_are_not_written(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info(
        "e",
        extra={
            "kp_result": Decimal("10.00"),
            "kp_error_code": ["ACME"],
            "kp_status": float("nan"),
        },
    )
    out = capsys.readouterr().out
    assert "10.00" not in out and "ACME" not in out
    line = json.loads(out)
    assert line["result"] == "<Decimal>"
    assert line["error_code"] == "<list>"
    assert line["status"] is None


def test_correlation_id_comes_from_the_context_variable(capsys):
    configure_logging(service="api")

    def log() -> None:
        correlation_id_var.set("0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d")
        logging.getLogger("t").info("e")

    contextvars.Context().run(log)
    assert last_line(capsys)["correlation_id"] == "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"


def test_correlation_id_is_absent_and_not_generated_when_none_is_set(capsys):
    configure_logging(service="api")
    contextvars.Context().run(logging.getLogger("t").info, "e")
    assert "correlation_id" not in last_line(capsys)
    assert contextvars.Context().run(correlation_id_var.get) is None


def test_context_correlation_id_wins_over_an_extra_but_an_extra_fills_a_gap(capsys):
    configure_logging(service="api")

    def log_with_context() -> None:
        correlation_id_var.set("from-context")
        logging.getLogger("t").info("e", extra={"kp_correlation_id": "from-extra"})

    contextvars.Context().run(log_with_context)
    assert last_line(capsys)["correlation_id"] == "from-context"

    contextvars.Context().run(
        logging.getLogger("t").info, "e", extra={"kp_correlation_id": "from-extra"}
    )
    assert last_line(capsys)["correlation_id"] == "from-extra"


def test_service_cannot_be_overridden_by_an_extra(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("e", extra={"kp_service": "spoofed"})
    assert last_line(capsys)["service"] == "api"


def test_configure_logging_twice_does_not_duplicate_lines(capsys):
    configure_logging(service="api")
    configure_logging(service="worker")
    logging.getLogger("t").info("once")
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["service"] == "worker"


def test_configure_logging_applies_the_level(capsys):
    configure_logging(service="api", level="WARNING")
    logging.getLogger("t").info("quiet")
    logging.getLogger("t").warning("loud")
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line)["event"] for line in lines] == ["loud"]


def test_configure_logging_accepts_a_lower_case_level():
    configure_logging(service="api", level="debug")
    assert logging.getLogger().level == logging.DEBUG


def test_configure_logging_writes_to_stdout_not_stderr(capsys):
    configure_logging(service="api")
    logging.getLogger("t").error("e")
    captured = capsys.readouterr()
    assert captured.out and not captured.err


def test_formatter_can_be_used_directly():
    formatter = SafeJsonFormatter(service="api")
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "direct %s", ("secret",), None
    )
    line = json.loads(formatter.format(record))
    assert line["event"] == "direct %s"
    assert "secret" not in json.dumps(line)
