"""The guard against a test that leaves logging or the correlation ID changed (Task 36).

Before the guard, an integration test that stored a correlation ID in the worker's main
context made four unit tests fail, much later and in another file, only when both kinds
of test ran in one process. These tests prove the guard names the test that leaves the
state behind, and that it puts the state back for the tests that follow.
"""

import contextvars
import logging
import os
import subprocess
import sys
import textwrap
from pathlib import Path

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


def changes_made_by(change) -> list[str]:
    """What the guard reports for `change`. The process is put back afterwards."""
    before = snapshot_state()
    try:
        change()
        return describe_changes(before, snapshot_state())
    finally:
        restore_state(before)


def test_a_clean_test_reports_no_change():
    assert changes_made_by(lambda: None) == []


def test_a_handler_left_on_the_root_logger_is_reported():
    handler = logging.NullHandler()
    [change] = changes_made_by(lambda: logging.getLogger().addHandler(handler))
    assert change.startswith("logger 'root': handlers changed from")
    assert change.endswith("'NullHandler']")
    assert handler not in logging.getLogger().handlers


def test_a_changed_root_level_is_reported():
    level = logging.getLogger().level
    changes = changes_made_by(lambda: logging.getLogger().setLevel(logging.CRITICAL))
    assert changes == [
        f"logger 'root': level changed from {level} to {logging.CRITICAL}"
    ]
    assert logging.getLogger().level == level


def test_a_changed_uvicorn_logger_is_reported():
    logger = logging.getLogger("uvicorn.error")
    propagate = logger.propagate

    def change() -> None:
        logger.propagate = not propagate

    changes = changes_made_by(change)
    assert changes == [
        f"logger 'uvicorn.error': propagate changed from {propagate!r}"
        f" to {not propagate!r}"
    ]
    assert logger.propagate is propagate


def test_a_disabled_kanakku_logger_is_reported():
    logger = logging.getLogger("kanakku.platform.web.problems")

    def change() -> None:
        logger.disabled = True

    assert changes_made_by(change) == [
        "logger 'kanakku.platform.web.problems': disabled changed from False to True"
    ]
    assert logger.disabled is False


def test_logging_disable_is_reported():
    assert changes_made_by(lambda: logging.disable(logging.ERROR)) == [
        f"logging.disable level changed from 0 to {logging.ERROR}"
    ]
    assert logging.root.manager.disable == 0


def test_a_correlation_id_stored_outside_a_request_is_reported():
    """`current_correlation_id()` stores the ID it generates: the Task 36 leak."""

    def change() -> None:
        # Not `contextvars.Context().run`: a test body shares the worker's context.
        assert correlation_id_var.get() is None
        current_correlation_id()

    [change_text] = changes_made_by(change)
    assert change_text.startswith(
        "the correlation ID of the context changed from None to '"
    )
    assert correlation_id_var.get() is None


def test_a_correlation_id_set_in_another_context_is_not_a_leak():
    def change() -> None:
        contextvars.copy_context().run(current_correlation_id)

    assert changes_made_by(change) == []


def test_a_correlation_id_that_was_set_and_reset_is_not_a_leak():
    def change() -> None:
        token = correlation_id_var.set(VALID_ID)
        correlation_id_var.reset(token)

    assert changes_made_by(change) == []


def test_pytests_own_capture_handlers_are_not_a_change():
    """pytest adds and removes its capture handlers around each phase of a test."""
    handler = LogCaptureHandler()
    assert changes_made_by(lambda: logging.getLogger().addHandler(handler)) == []


def test_a_logger_created_with_the_default_state_is_not_a_change():
    assert changes_made_by(lambda: logging.getLogger("kanakku.new.module")) == []


def test_preserved_logging_leaves_the_state_the_guard_compares():
    def change() -> None:
        with preserved_logging():
            logging.getLogger().addHandler(logging.NullHandler())
            logging.getLogger().setLevel(logging.DEBUG)
            logging.getLogger("uvicorn").handlers.clear()

    assert changes_made_by(change) == []


# --- The fixture itself, in a session of its own ------------------------------------

POLLUTERS = textwrap.dedent(
    """
    import logging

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
    """
)


def test_the_fixture_fails_the_test_that_leaves_state_and_only_that_one(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        "from tests.conftest import process_state_is_unchanged  # noqa: F401\n",
        encoding="utf-8",
    )
    (tmp_path / "test_polluters.py").write_text(POLLUTERS, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(BACKEND), "PYTHONDONTWRITEBYTECODE": "1"}

    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rE"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    out = done.stdout
    assert done.returncode == 1, out
    # Every test body passes. The two that leave state fail at teardown, the three
    # that follow them (b, d, e) see a clean process.
    assert "5 passed, 2 errors" in out, out
    assert "ERROR test_polluters.py::test_a_leaves_a_handler" in out
    assert "ERROR test_polluters.py::test_c_leaves_a_correlation_id" in out
    assert "logger 'root': handlers changed" in out
    assert "the correlation ID of the context changed from None" in out


def test_the_guard_applies_to_every_test(request):
    assert "process_state_is_unchanged" in request.fixturenames
