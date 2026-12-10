"""Fixtures for every test (Task 36).

A worker process runs many tests. State that one test leaves behind in the process, in
the loggers or in the context, reaches the next test, and that test fails for a reason
that has nothing to do with it. The guard below makes the test that leaves the state
behind fail, with a message that names it.
"""

from collections.abc import Iterator

import pytest

from tests.logging_state import describe_changes, restore_state, snapshot_state


@pytest.fixture(autouse=True)
def process_state_is_unchanged() -> Iterator[None]:
    """Fail a test that leaves logging or the correlation ID changed.

    The guard puts the state back first, so one leak fails one test and not the tests
    that follow it. A test that changes the state on purpose restores it itself, by a
    fixture or by `preserved_logging`.
    """
    before = snapshot_state()
    yield
    changes = describe_changes(before, snapshot_state())
    if changes:
        restore_state(before)
        pytest.fail(
            "The test left the process in a different state, which would break the"
            " tests that run after it in this worker:\n  "
            + "\n  ".join(changes)
            + "\nRestore the state in a fixture (`preserved_logging` in"
            " tests/logging_state.py restores the loggers) or run the code in"
            " `contextvars.copy_context().run`.",
            pytrace=False,
        )
