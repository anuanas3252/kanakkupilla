import contextvars
import json
import logging
import sys
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from kanakku.kernel.redaction import SAFE_LOG_FIELDS
from kanakku.platform.telemetry.correlation import correlation_id_var
from kanakku.platform.telemetry.logging import SafeJsonFormatter, configure_logging

VALID_ID = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
OTHER_ID = "0193b2c4-aaaa-7a3b-8c4d-5e6f7a8b9c0d"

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
        correlation_id_var.set(VALID_ID)
        logging.getLogger("t").info("e", extra={"kp_correlation_id": OTHER_ID})

    contextvars.Context().run(log_with_context)
    assert last_line(capsys)["correlation_id"] == VALID_ID

    contextvars.Context().run(
        logging.getLogger("t").info, "e", extra={"kp_correlation_id": OTHER_ID}
    )
    assert last_line(capsys)["correlation_id"] == OTHER_ID


def test_a_uuid_object_works_as_a_correlation_id_extra(capsys):
    configure_logging(service="api")
    contextvars.Context().run(
        logging.getLogger("t").info, "e", extra={"kp_correlation_id": UUID(OTHER_ID)}
    )
    assert last_line(capsys)["correlation_id"] == OTHER_ID


@pytest.mark.parametrize(
    "bad",
    [
        "from-extra",
        "abc\r\nInjected: 1",
        OTHER_ID + "\n",
        OTHER_ID + "0",
        "PAYEE-ACME-10.00",
        12345,
        ["x"],
        None,
    ],
)
def test_a_correlation_id_extra_that_is_not_id_shaped_is_dropped(capsys, bad):
    configure_logging(service="api")
    contextvars.Context().run(
        logging.getLogger("t").info, "e", extra={"kp_correlation_id": bad}
    )
    out = capsys.readouterr().out
    assert "correlation_id" not in json.loads(out)
    for leaked in ("from-extra", "Injected", "ACME", "12345"):
        assert leaked not in out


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


def test_configure_logging_with_an_unknown_level_changes_nothing():
    root = logging.getLogger()
    configure_logging(service="api", level="ERROR")
    handlers, level = list(root.handlers), root.level
    with pytest.raises(ValueError, match="log level"):
        configure_logging(service="worker", level="loud")
    assert root.handlers == handlers
    assert root.level == level == logging.ERROR


def test_configure_logging_with_an_unknown_level_installs_no_handler():
    root = logging.getLogger()
    before = list(root.handlers)
    with pytest.raises(ValueError, match="log level"):
        configure_logging(service="api", level="loud")
    assert root.handlers == before


def _recurse_forever() -> None:
    _recurse_forever()


def test_exception_frames_keep_only_the_last_25(capsys):
    configure_logging(service="api")
    try:
        _recurse_forever()
    except RecursionError:
        logging.getLogger("t").exception("unexpected_error")
    frames = last_line(capsys)["exc_frames"]
    assert len(frames) == 25
    assert all(frame.endswith(":_recurse_forever") for frame in frames)


def test_exception_frames_are_all_kept_when_there_are_25_or_fewer(capsys):
    configure_logging(service="api")

    def nest(depth: int) -> None:
        if depth == 0:
            raise ValueError
        nest(depth - 1)

    try:
        nest(23)  # 24 nest frames plus this test's own frame
    except ValueError:
        logging.getLogger("t").exception("unexpected_error")
    frames = last_line(capsys)["exc_frames"]
    assert len(frames) == 25
    assert frames[0].endswith(
        ":test_exception_frames_are_all_kept_when_there_are_25_or_fewer"
    )


class _BrokenStdout:
    """A stdout whose write fails the way a full disk or a closed pipe does."""

    def write(self, text: str) -> int:
        raise OSError("disk full SECRET-EXC")

    def flush(self) -> None:
        return None


LEAKS = (
    "PAYEE-ACME-10.00",
    "SECRET-ARG",
    "SECRET-EXC",
    "disk full",
    "signin failed",
    "Traceback",
    "Message:",
    "Arguments:",
)


def test_a_failed_stdout_write_leaks_nothing_to_stderr(capsys, monkeypatch):
    configure_logging(service="api")
    monkeypatch.setattr(sys, "stdout", _BrokenStdout())
    logging.getLogger("t").info("signin failed for %s", "PAYEE-ACME-10.00")
    err = capsys.readouterr().err
    assert err == "logging failure\n"
    for leaked in LEAKS:
        assert leaked not in err


def test_a_formatter_failure_leaks_nothing_to_stderr(capsys, monkeypatch):
    def broken_format(self, record):
        raise ValueError("disk full SECRET-EXC")

    configure_logging(service="api")
    monkeypatch.setattr(SafeJsonFormatter, "format", broken_format)
    logging.getLogger("t").info("signin failed for %s", "SECRET-ARG")
    captured = capsys.readouterr()
    assert captured.err == "logging failure\n"
    assert captured.out == ""
    for leaked in LEAKS:
        assert leaked not in captured.err


def test_a_failure_to_report_a_logging_failure_is_swallowed(monkeypatch):
    class BrokenStderr:
        def write(self, text: str) -> int:
            raise OSError("stderr closed")

    configure_logging(service="api")
    monkeypatch.setattr(sys, "stdout", _BrokenStdout())
    monkeypatch.setattr(sys, "stderr", BrokenStderr())
    logging.getLogger("t").info("e")  # must not raise


def test_a_huge_int_extra_neither_crashes_nor_leaks(capsys):
    configure_logging(service="api")
    logging.getLogger("t").info("e", extra={"kp_status": 10**5000, "kp_result": "ok"})
    captured = capsys.readouterr()
    assert captured.err == ""
    line = json.loads(captured.out)
    assert line["status"] == "<int>"
    assert line["result"] == "ok"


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
