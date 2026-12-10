"""Structured JSON logs with a field allowlist (SR-20).

A log line is one JSON object on stdout. Its keys are `ts`, `level`, `logger`, `event`,
`service`, `correlation_id`, the allowlisted extras, and for an exception `exc_type` and
`exc_frames`. The formatter never writes `record.getMessage()`, the arguments, the
exception message, or any extra that is not on the allowlist.

Callers pass the allowlisted fields as extras with a `kp_` prefix:

    logger.info("auth.signin", extra={"kp_result": "failure", "kp_module": "identity"})

The prefix exists because `module` is a built-in `LogRecord` attribute, and the stdlib
raises `KeyError` when `extra` names one. The formatter writes the field without the
prefix.
"""

import contextlib
import json
import logging
import math
import sys
import traceback
from datetime import UTC, datetime
from typing import Final, TextIO
from uuid import UUID

from kanakku.kernel.redaction import SAFE_LOG_FIELDS, redact_mapping
from kanakku.platform.telemetry.correlation import (
    correlation_id_var,
    is_correlation_id,
)

EXTRA_PREFIX: Final = "kp_"
# A RecursionError gives about 1000 frames. The innermost ones are the useful ones.
MAX_EXC_FRAMES: Final = 25
# An int outside the signed 64-bit range is not a status or a duration. A huge one
# would also make `json.dumps` raise (the 4300-digit limit).
_INT_LIMIT: Final = 2**63


def _plain(value: object) -> object:
    """Return `value` if it is plain data. Otherwise return a placeholder with its type.

    A placeholder never shows the value, so an object that holds money cannot be written
    through its `str()`.
    """
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return value if -_INT_LIMIT <= value < _INT_LIMIT else "<int>"
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, UUID):
        return str(value)
    return f"<{type(value).__name__}>"


class SafeJsonFormatter(logging.Formatter):
    """Format a record as one JSON line that holds only allowlisted data."""

    def __init__(self, *, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        # Never `record.getMessage()`: it would interpolate the arguments.
        msg = record.msg
        event = msg if isinstance(msg, str) else type(msg).__name__
        created = datetime.fromtimestamp(record.created, UTC)
        line: dict[str, object] = {
            "ts": created.isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
            "service": self._service,
        }
        correlation_id = correlation_id_var.get()
        if correlation_id is not None:
            line["correlation_id"] = correlation_id

        # An extra fills a key only when the formatter has not set it. So `service`
        # always comes from `configure_logging`, and `correlation_id` from the context
        # when there is one.
        prefixed = {
            key.removeprefix(EXTRA_PREFIX): value
            for key, value in vars(record).items()
            if key.startswith(EXTRA_PREFIX)
        }
        for key, value in sorted(redact_mapping(prefixed, SAFE_LOG_FIELDS).items()):
            plain = _plain(value)
            # The middleware checks the shape of an incoming ID. Check an extra too.
            if key == "correlation_id" and not (
                isinstance(plain, str) and is_correlation_id(plain)
            ):
                continue
            line.setdefault(key, plain)

        exc_info = record.exc_info
        if exc_info is not None and exc_info[0] is not None:
            line["exc_type"] = exc_info[0].__qualname__
            frames = traceback.extract_tb(exc_info[2])[-MAX_EXC_FRAMES:]
            line["exc_frames"] = [
                f"{frame.filename}:{frame.lineno}:{frame.name}" for frame in frames
            ]
        return json.dumps(line, separators=(",", ":"))


class _StdoutHandler(logging.StreamHandler[TextIO]):
    """Write to `sys.stdout` as it is at emit time, so a swapped stdout is not stale."""

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stdout
        super().emit(record)

    def handleError(self, record: logging.LogRecord) -> None:
        # The stdlib version writes the traceback, the message and the arguments to
        # stderr. SR-20 forbids that data. Write a fixed line instead, and never raise.
        with contextlib.suppress(OSError, ValueError):
            sys.stderr.write("logging failure\n")


def configure_logging(*, service: str, level: str = "INFO") -> None:
    """Send every log record, from any logger, to stdout as safe JSON.

    Call it once at process start. A second call replaces the first. An unknown
    `level` raises `ValueError` before anything is installed.
    """
    numeric_level = logging.getLevelNamesMapping().get(level.upper())
    if numeric_level is None:
        message = f"Unknown log level: {level!r}"
        raise ValueError(message)
    root = logging.getLogger()
    for handler in [h for h in root.handlers if isinstance(h, _StdoutHandler)]:
        root.removeHandler(handler)
    handler = _StdoutHandler(sys.stdout)
    handler.setFormatter(SafeJsonFormatter(service=service))
    root.addHandler(handler)
    root.setLevel(numeric_level)
