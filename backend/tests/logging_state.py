"""Save, restore, and guard the process's logging set-up around a test.

`build_app` configures logging for the whole process (Task 18): it installs the JSON
handler on the root logger and takes uvicorn's loggers back. A test that builds an app
restores the set-up afterwards (`preserved_logging`), so the next test starts from the
same state.

One worker process runs many tests, so state that a test leaves behind reaches the next
one (Task 36). `tests/conftest.py` takes a snapshot before each test and compares it
afterwards, so the test that leaves state behind is the one that fails. The snapshot
covers the root logger and the `kanakku` and `uvicorn` loggers (handlers, level,
propagation, `disabled`), the global `logging.disable` level, and the correlation ID of
the context.

The context part matters because `current_correlation_id()` stores the ID it generates
in the calling context. Called outside a request, in a test body or a fixture, it keeps
that ID in the worker's main context for every later test. A `TestClient` request then
starts from that stale ID, and a log line written after the middleware has reset the
variable (the one the 500 handler writes) shows it in place of the request's own.
"""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final

from kanakku.platform.telemetry.correlation import correlation_id_var

SERVER_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")
ROOT: Final = "root"
# The guard watches the root logger and the loggers that the app and its server own. A
# library sets its own logger up once, when a test first imports it (psycopg sets its
# level to WARNING), and that is not state that a test leaves behind.
GUARDED_PREFIXES: Final = ("kanakku", "uvicorn")


@contextmanager
def preserved_logging() -> Iterator[None]:
    root = logging.getLogger()
    root_state = (list(root.handlers), root.level)
    server_state = {
        name: (list(logger.handlers), logger.propagate, logger.level)
        for name in SERVER_LOGGERS
        for logger in [logging.getLogger(name)]
    }
    try:
        yield
    finally:
        root.handlers[:] = root_state[0]
        root.setLevel(root_state[1])
        for name, (handlers, propagate, level) in server_state.items():
            logger = logging.getLogger(name)
            logger.handlers[:] = handlers
            logger.propagate = propagate
            logger.setLevel(level)


@dataclass(frozen=True, slots=True)
class LoggerState:
    """What a test may change on one logger. The defaults are those of a new logger."""

    handlers: tuple[logging.Handler, ...] = ()
    level: int = logging.NOTSET
    propagate: bool = True
    disabled: bool = False


@dataclass(frozen=True, slots=True)
class ProcessState:
    loggers: Mapping[str, LoggerState]
    disable_level: int
    correlation_id: str | None


def _is_pytest_handler(handler: logging.Handler) -> bool:
    """pytest puts its own capture handlers on the root logger for each test phase.

    The guard leaves them out of the snapshot, and `restore_state` leaves them where
    they are, so it cannot see a pytest handler that a test leaked, by design. A test
    that adds one must remove it itself. `tests/tooling/test_process_state_guard.py`
    counts the root handlers around each of its own tests for that reason.
    """
    return type(handler).__module__.startswith("_pytest.")


def _logger_state(logger: logging.Logger) -> LoggerState:
    return LoggerState(
        handlers=tuple(h for h in logger.handlers if not _is_pytest_handler(h)),
        level=logger.level,
        propagate=logger.propagate,
        disabled=logger.disabled,
    )


def _loggers() -> dict[str, logging.Logger]:
    loggers = {ROOT: logging.getLogger()}
    for name, logger in list(logging.root.manager.loggerDict.items()):
        guarded = name.split(".")[0] in GUARDED_PREFIXES
        if guarded and isinstance(logger, logging.Logger):
            loggers[name] = logger
    return loggers


def snapshot_state() -> ProcessState:
    return ProcessState(
        loggers={name: _logger_state(lg) for name, lg in _loggers().items()},
        disable_level=logging.root.manager.disable,
        correlation_id=correlation_id_var.get(),
    )


def describe_changes(before: ProcessState, after: ProcessState) -> list[str]:
    """Name each difference between two snapshots.

    A logger that did not exist in `before` and has the default state in `after` is not
    a difference.
    """
    changes: list[str] = []
    default = LoggerState()
    for name in sorted(before.loggers.keys() | after.loggers.keys()):
        was = before.loggers.get(name, default)
        now = after.loggers.get(name, default)
        if was.handlers != now.handlers:
            changes.append(
                f"logger {name!r}: handlers changed from"
                f" {[type(h).__name__ for h in was.handlers]}"
                f" to {[type(h).__name__ for h in now.handlers]}"
            )
        for field in ("level", "propagate", "disabled"):
            if getattr(was, field) != getattr(now, field):
                changes.append(
                    f"logger {name!r}: {field} changed from"
                    f" {getattr(was, field)!r} to {getattr(now, field)!r}"
                )
    if before.disable_level != after.disable_level:
        changes.append(
            f"logging.disable level changed from {before.disable_level}"
            f" to {after.disable_level}"
        )
    if before.correlation_id != after.correlation_id:
        changes.append(
            f"the correlation ID of the context changed from {before.correlation_id!r}"
            f" to {after.correlation_id!r}"
        )
    return changes


def restore_state(before: ProcessState) -> None:
    """Put the process back as `before` describes it, so one leak fails one test."""
    default = LoggerState()
    for name, logger in _loggers().items():
        wanted = before.loggers.get(name, default)
        if _logger_state(logger) == wanted:
            continue
        kept = [h for h in logger.handlers if _is_pytest_handler(h)]
        logger.handlers[:] = [*kept, *wanted.handlers]
        logger.setLevel(wanted.level)
        logger.propagate = wanted.propagate
        logger.disabled = wanted.disabled
    logging.disable(before.disable_level)
    correlation_id_var.set(before.correlation_id)
