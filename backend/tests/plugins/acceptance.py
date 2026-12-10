"""Acceptance-scenario tags for pytest (TEST 4.3).

Tag a test with the scenario it proves: ``@pytest.mark.at("AT-07")``. A test may carry
several tags, and a class tag covers every test in the class.

* ``--at AT-07`` keeps only the tests that carry that ID. If none does, the run says so
  and pytest exits with status 5 (no tests collected).
* ``--at-list`` prints each tagged ID once, one per line, and runs nothing (it implies
  ``--collect-only``). ``infra/scripts/at_report.py`` reads this output.

Load the plugin with ``-p tests.plugins.acceptance`` (set in ``addopts``). A malformed
tag is a usage error at collection, so a typo can never leave a test silently untagged.
"""

import re
from collections.abc import Iterable

import pytest

AT_ID = re.compile(r"AT-\d{2}")

_AT_LIST_KEY = pytest.StashKey[list[str]]()
_NO_MATCH_KEY = pytest.StashKey[str]()


def validate_at_id(value: object) -> str:
    """Return `value` if it is an acceptance scenario ID like ``AT-07``, else raise."""
    if isinstance(value, str) and AT_ID.fullmatch(value):
        return value
    raise ValueError(f"{value!r} is not an acceptance scenario ID like 'AT-07'")


def ids_from_marks(marks: Iterable[pytest.Mark]) -> list[str]:
    """Return the IDs of the `at` marks, each of which must carry one valid ID."""
    ids: list[str] = []
    for mark in marks:
        if len(mark.args) != 1 or mark.kwargs:
            raise ValueError(
                'use one positional ID, for example @pytest.mark.at("AT-07"); '
                f"got args={mark.args!r} kwargs={mark.kwargs!r}"
            )
        ids.append(validate_at_id(mark.args[0]))
    return ids


def scenario_ids(item: pytest.Item) -> list[str]:
    """Return the acceptance IDs a test carries (own, class and module marks)."""
    return ids_from_marks(item.iter_markers(name="at"))


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("acceptance", "acceptance scenario tags")
    group.addoption(
        "--at",
        action="store",
        default=None,
        metavar="ID",
        help="run only the tests tagged @pytest.mark.at(ID), for example AT-07",
    )
    group.addoption(
        "--at-list",
        action="store_true",
        default=False,
        help="print the acceptance IDs that tests carry, one per line, and run nothing",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        'at(id): the acceptance scenario this test proves, for example at("AT-07")',
    )
    wanted = config.getoption("at")
    listing = config.getoption("at_list")
    if wanted is not None:
        try:
            validate_at_id(wanted)
        except ValueError as error:
            raise pytest.UsageError(f"--at: {error}") from error
        if listing:
            raise pytest.UsageError("--at and --at-list cannot be used together")
    if listing:
        config.option.collectonly = True


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    carried: dict[pytest.Item, list[str]] = {}
    for item in items:
        try:
            carried[item] = scenario_ids(item)
        except ValueError as error:
            raise pytest.UsageError(f"{item.nodeid}: bad at mark: {error}") from error

    wanted = config.getoption("at")
    if config.getoption("at_list"):
        config.stash[_AT_LIST_KEY] = sorted(
            {i for ids in carried.values() for i in ids}
        )
        keep: list[pytest.Item] = []
    elif wanted is not None:
        keep = [item for item in items if wanted in carried[item]]
        if not keep:
            config.stash[_NO_MATCH_KEY] = (
                f'no test carries @pytest.mark.at("{wanted}"), so nothing was run'
            )
    else:
        return

    deselected = [item for item in items if item not in keep]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
    items[:] = keep


def pytest_report_collectionfinish(config: pytest.Config) -> list[str]:
    """Print the IDs for --at-list, or the reason an --at run selected nothing."""
    lines: list[str] = []
    if _AT_LIST_KEY in config.stash:
        listed = config.stash[_AT_LIST_KEY]
        lines.extend(listed)
    if _NO_MATCH_KEY in config.stash:
        reason = config.stash[_NO_MATCH_KEY]
        lines.append(reason)
    return lines


def pytest_sessionfinish(session: pytest.Session) -> None:
    """A listing that finds no tagged test is a success, not pytest's status 5."""
    if (
        session.config.getoption("at_list")
        and session.exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED
    ):
        session.exitstatus = pytest.ExitCode.OK
