"""The guard against a test that leaves logging or the correlation ID changed (Task 36).

Before the guard, an integration test that stored a correlation ID in the worker's main
context made four unit tests fail, much later and in another file, only when both kinds
of test ran in one process. These tests prove the guard names the test that leaves the
state behind, and that it puts the state back for the tests that follow.

Each test here changes the process on purpose, so each one undoes its own change in a
`finally`. The guard must not be what cleans up after its own tests. It cannot see a
pytest capture handler that a test leaves on the root logger (see `_is_pytest_handler`),
so `root_handlers_are_unchanged` below counts them around every test in this module.
"""

import contextvars
import logging
import os
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from _pytest.logging import LogCaptureHandler

from kanakku.platform.telemetry.correlation import (
    correlation_id_var,
    current_correlation_id,
)
from tests.logging_state import (
    describe_changes,
    preserved_logging,
    restore_state,
    snapshot_state,
)

BACKEND = Path(__file__).resolve().parents[2]
VALID_ID = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"


def root_handler_kinds() -> list[str]:
    return [type(handler).__name__ for handler in logging.getLogger().handlers]


@pytest.fixture(autouse=True)
def root_handlers_are_unchanged() -> Iterator[None]:
    """Fail a test of this module that leaves a handler on the root logger.

    pytest adds the same number of capture handlers to the root logger in the set-up
    phase and in the teardown phase of a test, so the lists are equal unless a test left
    a handler behind. This includes a pytest handler, which the guard does not see.
    """
    before = root_handler_kinds()
    yield
    assert root_handler_kinds() == before, "the test left a handler on the root logger"


def changes_made_by(
    change: Callable[[], object], undo: Callable[[], object]
) -> list[str]:
    """What the guard reports after `change()`. `undo()` runs afterwards, always."""
    before = snapshot_state()
    try:
        change()
        return describe_changes(before, snapshot_state())
    finally:
        undo()


def nothing() -> None:
    return None


def test_a_clean_test_reports_no_change():
    assert changes_made_by(nothing, nothing) == []


def test_a_handler_left_on_the_root_logger_is_reported():
    root = logging.getLogger()
    handler = logging.NullHandler()
    [change] = changes_made_by(
        lambda: root.addHandler(handler), lambda: root.removeHandler(handler)
    )
    assert change.startswith("logger 'root': handlers changed from")
    assert change.endswith("'NullHandler']")


def test_a_changed_root_level_is_reported():
    root = logging.getLogger()
    level = root.level
    changes = changes_made_by(
        lambda: root.setLevel(logging.CRITICAL), lambda: root.setLevel(level)
    )
    assert changes == [
        f"logger 'root': level changed from {level} to {logging.CRITICAL}"
    ]


def test_a_changed_uvicorn_logger_is_reported():
    logger = logging.getLogger("uvicorn.error")
    propagate = logger.propagate

    def change() -> None:
        logger.propagate = not propagate

    def undo() -> None:
        logger.propagate = propagate

    assert changes_made_by(change, undo) == [
        f"logger 'uvicorn.error': propagate changed from {propagate!r}"
        f" to {not propagate!r}"
    ]


def test_a_disabled_kanakku_logger_is_reported():
    logger = logging.getLogger("kanakku.platform.web.problems")

    def change() -> None:
        logger.disabled = True

    def undo() -> None:
        logger.disabled = False

    assert changes_made_by(change, undo) == [
        "logger 'kanakku.platform.web.problems': disabled changed from False to True"
    ]


def test_logging_disable_is_reported():
    assert changes_made_by(
        lambda: logging.disable(logging.ERROR), lambda: logging.disable(logging.NOTSET)
    ) == [f"logging.disable level changed from 0 to {logging.ERROR}"]


def test_a_correlation_id_stored_outside_a_request_is_reported():
    """`current_correlation_id()` stores the ID it generates: the Task 36 leak."""

    def change() -> None:
        # Not `contextvars.Context().run`: a test body shares the worker's context.
        assert correlation_id_var.get() is None
        current_correlation_id()

    [change_text] = changes_made_by(change, lambda: correlation_id_var.set(None))
    assert change_text.startswith(
        "the correlation ID of the context changed from None to '"
    )


def test_a_correlation_id_set_in_another_context_is_not_a_leak():
    def change() -> None:
        contextvars.copy_context().run(current_correlation_id)

    assert changes_made_by(change, nothing) == []


def test_a_correlation_id_that_was_set_and_reset_is_not_a_leak():
    def change() -> None:
        token = correlation_id_var.set(VALID_ID)
        correlation_id_var.reset(token)

    assert changes_made_by(change, nothing) == []


def test_pytests_own_capture_handlers_are_not_a_change():
    """pytest adds and removes its capture handlers around each phase of a test."""
    root = logging.getLogger()
    handler = LogCaptureHandler()
    assert (
        changes_made_by(
            lambda: root.addHandler(handler), lambda: root.removeHandler(handler)
        )
        == []
    )


def test_a_logger_created_with_the_default_state_is_not_a_change():
    assert (
        changes_made_by(lambda: logging.getLogger("kanakku.new.module"), nothing) == []
    )


def test_preserved_logging_leaves_the_state_the_guard_compares():
    def change() -> None:
        with preserved_logging():
            logging.getLogger().addHandler(logging.NullHandler())
            logging.getLogger().setLevel(logging.DEBUG)
            logging.getLogger("uvicorn").handlers.clear()

    assert changes_made_by(change, nothing) == []


# --- restore_state ------------------------------------------------------------------


def test_restore_state_puts_the_process_back():
    root = logging.getLogger()
    level = root.level
    handler = logging.NullHandler()
    logger = logging.getLogger("kanakku.platform.web.problems")
    before = snapshot_state()
    try:
        root.addHandler(handler)
        root.setLevel(logging.CRITICAL)
        logger.disabled = True
        logging.disable(logging.ERROR)
        current_correlation_id()
        assert len(describe_changes(before, snapshot_state())) == 5

        restore_state(before)

        assert describe_changes(before, snapshot_state()) == []
    finally:
        # By hand, so a broken `restore_state` fails this test, not the ones after it.
        root.removeHandler(handler)
        root.setLevel(level)
        logger.disabled = False
        logging.disable(logging.NOTSET)
        correlation_id_var.set(None)


def test_restore_state_leaves_pytests_own_handlers_on_the_logger():
    """`caplog` and the report sections read them while the test runs."""
    root = logging.getLogger()
    capture_handlers = [h for h in root.handlers if isinstance(h, LogCaptureHandler)]
    assert capture_handlers
    restore_state(snapshot_state())
    assert [h for h in root.handlers if isinstance(h, LogCaptureHandler)] == (
        capture_handlers
    )


# --- The fixtures themselves, in a session of their own -----------------------------

POLLUTERS = textwrap.dedent(
    """
    import logging

    from _pytest.logging import LogCaptureHandler

    from kanakku.platform.telemetry.correlation import (
        correlation_id_var,
        current_correlation_id,
    )


    def test_a_leaves_a_handler():
        logging.getLogger().addHandler(logging.NullHandler())


    def test_b_sees_the_handler_gone():
        kinds = [type(h).__name__ for h in logging.getLogger().handlers]
        assert "NullHandler" not in kinds


    def test_c_leaves_a_correlation_id():
        current_correlation_id()


    def test_d_sees_the_id_gone():
        assert correlation_id_var.get() is None


    def test_e_is_clean():
        assert correlation_id_var.get() is None


    def test_f_leaves_a_pytest_handler():
        # The guard does not see this one. The check of the module under test does.
        logging.getLogger().addHandler(LogCaptureHandler())
    """
)


def run_pytest(directory: Path) -> subprocess.CompletedProcess[str]:
    """Run pytest in a session of its own on `directory`, with `tests` importable."""
    env = {**os.environ, "PYTHONPATH": str(BACKEND), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rE"],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_the_fixtures_fail_the_test_that_leaves_state_and_only_that_one(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        "from tests.conftest import process_state_is_unchanged  # noqa: F401\n"
        "from tests.tooling.test_process_state_guard import (  # noqa: F401\n"
        "    root_handlers_are_unchanged,\n"
        ")\n",
        encoding="utf-8",
    )
    (tmp_path / "test_polluters.py").write_text(POLLUTERS, encoding="utf-8")

    done = run_pytest(tmp_path)

    out = done.stdout
    assert done.returncode == 1, out
    # Every test body passes. The three that leave state fail at teardown, the ones
    # that follow them (b, d, e) see a clean process.
    assert "6 passed, 3 errors" in out, out
    assert "ERROR test_polluters.py::test_a_leaves_a_handler" in out
    assert "ERROR test_polluters.py::test_c_leaves_a_correlation_id" in out
    assert "ERROR test_polluters.py::test_f_leaves_a_pytest_handler" in out
    assert "logger 'root': handlers changed" in out
    assert "the correlation ID of the context changed from None" in out
    assert "the test left a handler on the root logger" in out


def test_the_guard_applies_to_every_test(request):
    assert "process_state_is_unchanged" in request.fixturenames
