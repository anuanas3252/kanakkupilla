"""Tests for infra/scripts/check_exceptions.py (SECURITY 9: expired exceptions fail CI).

The pure functions take `today` explicitly. No test reads the clock.
"""

from datetime import date, timedelta
from pathlib import Path

import check_exceptions
import pytest

TODAY = date(2026, 12, 10)
HEADER = (
    "| ID | Finding | Owner | Reason | Risk | Expiry |\n|---|---|---|---|---|---|\n"
)
COLUMNS = ("id", "finding", "owner", "reason", "risk", "expiry")
VALID_ROW = {
    "id": "GHSA-aaaa-bbbb-cccc",
    "finding": "example-package 1.2.3 has a denial of service",
    "owner": "owner",
    "reason": "No fixed release exists yet",
    "risk": "Low. The affected code path is not used",
    "expiry": "2027-01-15",
}


def _row(**overrides: str) -> str:
    cells = {**VALID_ROW, **overrides}
    return "| " + " | ".join(cells[column] for column in COLUMNS) + " |\n"


def _document(
    *rows: str, intro: str = "# Security exceptions\n\nNo prose here.\n\n"
) -> str:
    return intro + HEADER + "".join(rows)


def _problems(*rows: str) -> list[str]:
    return check_exceptions.expired_or_incomplete(_document(*rows), TODAY)


def _ignored(*rows: str) -> list[str]:
    return check_exceptions.ignored_ids(_document(*rows), TODAY)


def test_empty_table_passes():
    assert _problems() == []
    assert _ignored() == []


def test_valid_unexpired_row_passes():
    assert _problems(_row()) == []


def test_expired_row_is_reported():
    problems = _problems(_row(id="GHSA-old-old-old", expiry="2026-12-01"))

    assert len(problems) == 1
    assert "GHSA-old-old-old" in problems[0]
    assert "expired" in problems[0]
    assert "2026-12-01" in problems[0]


def test_row_expiring_today_is_expired():
    """The exception holds until the day before its expiry date. Today is too late."""
    row = _row(id="GHSA-today-today-today", expiry="2026-12-10")

    assert any("expired" in problem for problem in _problems(row))
    assert _ignored(row) == []


def test_row_expiring_tomorrow_still_holds():
    row = _row(id="GHSA-tomorrow-tomorrow-1", expiry="2026-12-11")

    assert _problems(row) == []
    assert _ignored(row) == ["GHSA-tomorrow-tomorrow-1"]


def test_missing_owner_is_reported():
    problems = _problems(_row(owner=""))

    assert len(problems) == 1
    assert "missing owner" in problems[0]


@pytest.mark.parametrize("column", COLUMNS)
def test_every_empty_cell_is_reported(column):
    problems = _problems(_row(**{column: " "}))

    assert any(f"missing {column}" in problem for problem in problems), problems


def test_future_row_is_ignored_for_pip_audit():
    ids = _ignored(
        _row(id="GHSA-first-first-first", expiry="2027-01-01"),
        _row(id="CVE-2026-12345", expiry="2027-02-01"),
    )

    assert ids == ["GHSA-first-first-first", "CVE-2026-12345"]


def test_expired_row_is_not_ignored_for_pip_audit():
    ids = _ignored(
        _row(id="GHSA-old-old-old", expiry="2026-12-09"),
        _row(id="GHSA-new-new-new", expiry="2027-01-01"),
    )

    assert ids == ["GHSA-new-new-new"]


def test_malformed_row_is_not_ignored_for_pip_audit():
    """A row with a missing cell must not suppress its advisory, even if unexpired."""
    assert _ignored(_row(id="GHSA-no-owner-here", owner="")) == []
    assert _ignored(_row(id="GHSA-bad-date-here", expiry="soon")) == []


@pytest.mark.parametrize(
    "expiry",
    [
        "20261231",
        "31/12/2026",
        "2026-13-01",
        "2026-02-30",
        "2027-1-5",
        "soon",
        "2027-01-01T00:00",
    ],
)
def test_expiry_must_be_a_real_yyyy_mm_dd_date(expiry):
    problems = _problems(_row(expiry=expiry))

    assert any("YYYY-MM-DD" in problem for problem in problems), problems
    assert _ignored(_row(expiry=expiry)) == []


@pytest.mark.parametrize(
    "row",
    [
        "| GHSA-short-short-1 | finding | owner | reason | 2027-01-01 |\n",
        "| GHSA-long-long-lo | f | o | r | k | 2027-01-01 | surplus |\n",
    ],
    ids=["five-columns", "seven-columns"],
)
def test_row_with_wrong_column_count_is_reported(row):
    problems = _problems(row)

    assert any("6 columns" in problem for problem in problems), problems
    assert _ignored(row) == []


def test_row_without_outer_pipes_is_reported_not_skipped():
    """A row without a leading pipe is not part of the table. It must not vanish."""
    loose = "GHSA-loose-loose-1 | finding | owner | reason | risk | 2027-01-01\n"

    problems = _problems(loose)

    assert len(problems) == 1
    assert "pipe" in problems[0]


def test_document_without_a_table_is_reported():
    assert check_exceptions.expired_or_incomplete(
        "# Security exceptions\n\nNothing.\n", TODAY
    )
    assert check_exceptions.expired_or_incomplete("", TODAY)
    assert check_exceptions.ignored_ids("", TODAY) == []


def test_wrong_header_is_reported_and_nothing_is_ignored():
    markdown = (
        "| ID | Finding | Reason | Owner | Risk | Expiry |\n"
        "|---|---|---|---|---|---|\n" + _row()
    )

    assert check_exceptions.expired_or_incomplete(markdown, TODAY)
    assert check_exceptions.ignored_ids(markdown, TODAY) == []


def test_missing_separator_row_is_reported():
    markdown = "| ID | Finding | Owner | Reason | Risk | Expiry |\n" + _row()

    assert check_exceptions.expired_or_incomplete(markdown, TODAY)
    assert check_exceptions.ignored_ids(markdown, TODAY) == []


@pytest.mark.parametrize(
    "advisory",
    ["GHSA-x; rm -rf /", "--ignore-vuln", "A B", "$(whoami)", "-GHSA-1", "a`b`"],
)
def test_id_must_be_a_safe_token(advisory):
    """The ID goes to a shell command line: no spaces and no shell characters."""
    row = _row(id=advisory)

    assert any("ID" in problem for problem in _problems(row))
    assert _ignored(row) == []


def test_duplicate_id_is_reported_and_not_ignored():
    rows = (
        _row(id="GHSA-dup-dup-dup"),
        _row(id="GHSA-dup-dup-dup", expiry="2027-01-20"),
    )

    assert any("duplicate" in problem for problem in _problems(*rows))
    assert _ignored(*rows) == []


def test_expiry_more_than_90_days_away_is_reported():
    limit = TODAY + timedelta(days=90)
    beyond = limit + timedelta(days=1)

    assert _problems(_row(expiry=limit.isoformat())) == []
    problems = _problems(_row(expiry=beyond.isoformat()))
    assert any("90 days" in problem for problem in problems), problems
    assert _ignored(_row(expiry=beyond.isoformat())) == []


def test_escaped_pipe_stays_inside_its_cell():
    row = _row(finding=r"package a\|b has a flaw")

    assert _problems(row) == []


def test_one_bad_row_does_not_hide_good_ones_but_still_fails():
    rows = (
        _row(id="GHSA-good-good-good"),
        _row(id="GHSA-bad-bad-bad", owner=""),
    )

    assert len(_problems(*rows)) == 1
    assert _ignored(*rows) == ["GHSA-good-good-good"]


def _write(tmp_path: Path, markdown: str) -> Path:
    path = tmp_path / "security-exceptions.md"
    path.write_text(markdown, encoding="utf-8")
    return path


def test_main_exits_zero_for_a_valid_file(tmp_path, capsys):
    path = _write(tmp_path, _document(_row()))

    assert check_exceptions.main(["--file", str(path)], today=TODAY) == 0
    assert capsys.readouterr().err == ""


def test_main_exits_one_and_names_each_problem(tmp_path, capsys):
    path = _write(tmp_path, _document(_row(id="GHSA-old-old-old", expiry="2026-12-01")))

    assert check_exceptions.main(["--file", str(path)], today=TODAY) == 1
    assert "GHSA-old-old-old" in capsys.readouterr().err


def test_main_exits_one_when_the_file_is_missing(tmp_path, capsys):
    assert (
        check_exceptions.main(["--file", str(tmp_path / "nope.md")], today=TODAY) == 1
    )
    assert "nope.md" in capsys.readouterr().err


def test_main_prints_pip_audit_arguments(tmp_path, capsys):
    path = _write(
        tmp_path,
        _document(_row(id="GHSA-first-first-first"), _row(id="CVE-2026-12345")),
    )

    assert (
        check_exceptions.main(["--file", str(path), "--pip-audit-args"], today=TODAY)
        == 0
    )
    assert capsys.readouterr().out.split() == [
        "--ignore-vuln=GHSA-first-first-first",
        "--ignore-vuln=CVE-2026-12345",
    ]


def test_main_prints_no_pip_audit_arguments_for_an_empty_table(tmp_path, capsys):
    path = _write(tmp_path, _document())

    assert (
        check_exceptions.main(["--file", str(path), "--pip-audit-args"], today=TODAY)
        == 0
    )
    assert capsys.readouterr().out.strip() == ""


def test_main_prints_no_pip_audit_arguments_when_any_row_is_bad(tmp_path, capsys):
    """A failed check must never leave an ignore list on stdout for the scan to use."""
    path = _write(
        tmp_path,
        _document(
            _row(id="GHSA-good-good-good"),
            _row(id="GHSA-old-old-old", expiry="2026-12-10"),
        ),
    )

    assert (
        check_exceptions.main(["--file", str(path), "--pip-audit-args"], today=TODAY)
        == 1
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "GHSA-old-old-old" in captured.err


PENDING = "Pending owner approval."


def test_row_pending_owner_approval_is_judged_by_format_and_date_only():
    """The text of a cell never changes the verdict: a complete, unexpired row holds."""
    for cells in (
        {"reason": f"{PENDING} The base has no newer layer."},
        {"owner": "Pending owner approval"},
    ):
        row = _row(id="CVE-2026-78661", **cells)

        assert _problems(row) == []
        assert _ignored(row) == ["CVE-2026-78661"]


def test_row_pending_owner_approval_fails_the_scan_at_expiry():
    """Pending approval does not extend a row. On its expiry date the scan fails."""
    row = _row(
        id="CVE-2026-78661",
        reason=f"{PENDING} The base has no newer layer.",
        expiry="2026-12-11",
    )

    day_before, expiry_day = date(2026, 12, 10), date(2026, 12, 11)
    document = _document(row)
    assert check_exceptions.expired_or_incomplete(document, day_before) == []
    assert check_exceptions.ignored_ids(document, day_before) == ["CVE-2026-78661"]
    problems = check_exceptions.expired_or_incomplete(document, expiry_day)
    assert any("CVE-2026-78661 expired on 2026-12-11" in p for p in problems)
    assert check_exceptions.ignored_ids(document, expiry_day) == []


def test_pending_row_without_an_owner_is_still_incomplete():
    assert any("missing owner" in p for p in _problems(_row(owner="", reason=PENDING)))


def test_main_prints_one_id_per_line_for_trivy(tmp_path, capsys):
    path = _write(
        tmp_path,
        _document(_row(id="GHSA-first-first-first"), _row(id="CVE-2026-12345")),
    )

    assert check_exceptions.main(["--file", str(path), "--ids"], today=TODAY) == 0
    assert capsys.readouterr().out.splitlines() == [
        "GHSA-first-first-first",
        "CVE-2026-12345",
    ]


def test_main_prints_no_ids_for_an_empty_table(tmp_path, capsys):
    path = _write(tmp_path, _document())

    assert check_exceptions.main(["--file", str(path), "--ids"], today=TODAY) == 0
    assert capsys.readouterr().out == ""


def test_main_prints_no_ids_when_any_row_is_bad(tmp_path, capsys):
    """Same rule as the pip-audit list: a failed check leaves nothing on stdout."""
    path = _write(
        tmp_path,
        _document(
            _row(id="GHSA-good-good-good"), _row(id="GHSA-bad-bad-bad", owner="")
        ),
    )

    assert check_exceptions.main(["--file", str(path), "--ids"], today=TODAY) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "missing owner" in captured.err


def test_the_committed_exceptions_file_is_well_formed():
    """Structure only: a row that expires later must not turn this test red."""
    repository = Path(__file__).resolve().parents[3]
    markdown = (repository / "documents" / "security-exceptions.md").read_text(
        encoding="utf-8"
    )

    _, problems = check_exceptions.parse_exceptions(markdown)

    assert problems == []
