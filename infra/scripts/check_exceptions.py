"""Check documents/security-exceptions.md and print the exceptions that still hold.

Usage:
    python3 infra/scripts/check_exceptions.py [--file PATH] [--pip-audit-args | --ids]

SECURITY 9: every accepted scan exception has an owner, a reason, a risk and an
expiry date, and an expired exception fails CI. The check fails closed. A row that
is incomplete or malformed, an expired row, a missing table and a missing file all
give exit status 1.

With --pip-audit-args the script prints one `--ignore-vuln=<ID>` argument per
exception that still holds. With --ids it prints the same IDs one per line, the
format of a trivy ignore file. Either way it prints nothing at all when the check
fails, so a scan never gets an ignore list from a file that failed its own check.
Standard library only.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

DEFAULT_FILE = (
    Path(__file__).resolve().parents[2] / "documents" / "security-exceptions.md"
)
COLUMNS = ("ID", "Finding", "Owner", "Reason", "Risk", "Expiry")
HEADER_AND_SEPARATOR = 2  # the table lines before the first data row
MAX_DAYS_AHEAD = 90

# The ID reaches a command line, so it is a plain token: no spaces, no shell
# characters, and no leading dash that an option parser could take for a flag.
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")
EXPIRY_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
SEPARATOR_CELL = re.compile(r":?-{3,}:?")
UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
NO_PIPES = "a table row must start and end with a pipe"


@dataclass(frozen=True)
class ExceptionRow:
    id: str
    finding: str
    owner: str
    reason: str
    risk: str
    expiry: date
    line: int


def _cells(line: str) -> list[str] | None:
    """Split a table line into stripped cells, or None if an outer pipe is missing."""
    text = line.strip()
    if not text.startswith("|") or not text.endswith("|") or text.endswith("\\|"):
        return None
    return [cell.strip() for cell in UNESCAPED_PIPE.split(text)[1:-1]]


def _parse_date(text: str) -> date | None:
    """Parse YYYY-MM-DD only. fromisoformat alone also takes other ISO 8601 forms."""
    if not EXPIRY_PATTERN.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_row(number: int, cells: list[str]) -> tuple[ExceptionRow | None, list[str]]:
    if len(cells) != len(COLUMNS):
        found = len(cells)
        return None, [f"line {number}: expected {len(COLUMNS)} columns, found {found}"]
    problems = [
        f"line {number}: missing {column.lower()}"
        for column, cell in zip(COLUMNS, cells, strict=True)
        if not cell
    ]
    identifier, finding, owner, reason, risk, expiry_text = cells
    if identifier and not ID_PATTERN.fullmatch(identifier):
        problems.append(
            f"line {number}: ID {identifier!r} must be one token of letters, "
            "digits and . _ : -"
        )
    expiry = _parse_date(expiry_text)
    if expiry_text and expiry is None:
        problems.append(
            f"line {number}: expiry {expiry_text!r} must be a date as YYYY-MM-DD"
        )
    if problems or expiry is None:
        return None, problems
    return ExceptionRow(identifier, finding, owner, reason, risk, expiry, number), []


def _is_separator(cells: list[str]) -> bool:
    return len(cells) == len(COLUMNS) and all(
        SEPARATOR_CELL.fullmatch(cell) for cell in cells
    )


def parse_exceptions(markdown: str) -> tuple[list[ExceptionRow], list[str]]:
    """Read the exceptions table. Return the well-formed rows and every problem.

    A row with any problem is not returned, so it can never reach an ignore list.
    The checks here do not depend on the date.
    """
    problems: list[str] = []
    table: list[tuple[int, list[str]]] = []
    for number, line in enumerate(markdown.splitlines(), start=1):
        if line.lstrip().startswith("|"):
            cells = _cells(line)
            if cells is None:
                problems.append(f"line {number}: {NO_PIPES}")
            else:
                table.append((number, cells))
        elif "|" in line:
            # A row typed without its leading pipe is not a table row. Never skip it.
            problems.append(f"line {number}: {NO_PIPES}")

    header_text = " | ".join(COLUMNS)
    if not table:
        problems.append(f"no exceptions table found: expected the header {header_text}")
        return [], problems
    header_line, header = table[0]
    if tuple(header) != COLUMNS:
        problems.append(f"line {header_line}: the header must be exactly {header_text}")
        return [], problems
    if len(table) < HEADER_AND_SEPARATOR or not _is_separator(table[1][1]):
        problems.append(
            f"line {header_line + 1}: the header must be followed by a separator row"
        )
        return [], problems

    parsed: list[ExceptionRow] = []
    for number, cells in table[HEADER_AND_SEPARATOR:]:
        row, row_problems = _parse_row(number, cells)
        problems.extend(row_problems)
        if row is not None:
            parsed.append(row)

    counts = {row.id: sum(other.id == row.id for other in parsed) for row in parsed}
    for row in parsed:
        if counts[row.id] > 1:
            problems.append(f"line {row.line}: duplicate ID {row.id}")
    return [row for row in parsed if counts[row.id] == 1], problems


def _check(markdown: str, today: date) -> tuple[list[ExceptionRow], list[str]]:
    """Return the rows that hold today and every problem, in document order."""
    rows, problems = parse_exceptions(markdown)
    holding: list[ExceptionRow] = []
    latest = today + timedelta(days=MAX_DAYS_AHEAD)
    for row in rows:
        expiry = row.expiry.isoformat()
        if row.expiry <= today:
            # The exception holds until the day before its expiry date.
            problems.append(f"line {row.line}: {row.id} expired on {expiry}")
        elif row.expiry > latest:
            problems.append(
                f"line {row.line}: {row.id} expires on {expiry}, "
                f"more than {MAX_DAYS_AHEAD} days away"
            )
        else:
            holding.append(row)
    return holding, problems


def expired_or_incomplete(markdown: str, today: date) -> list[str]:
    """Return one message per problem. An empty list means the file passes."""
    return _check(markdown, today)[1]


def ignored_ids(markdown: str, today: date) -> list[str]:
    """Return the IDs of the well-formed rows that have not expired."""
    return [row.id for row in _check(markdown, today)[0]]


def main(argv: Sequence[str] | None = None, *, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the security exceptions file.")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--pip-audit-args",
        action="store_true",
        help="print one --ignore-vuln=ID per exception that still holds",
    )
    mode.add_argument(
        "--ids",
        action="store_true",
        help="print the ID of each exception that still holds, one per line",
    )
    args = parser.parse_args(argv)
    today = today or datetime.now(UTC).date()

    try:
        markdown = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"cannot read {args.file}: {error}\n")
        return 1

    holding, problems = _check(markdown, today)
    if problems:
        sys.stderr.write(f"{args.file}: {len(problems)} problem(s)\n")
        for problem in problems:
            sys.stderr.write(f"  {problem}\n")
        return 1
    if args.pip_audit_args:
        for row in holding:
            sys.stdout.write(f"--ignore-vuln={row.id}\n")
    elif args.ids:
        for row in holding:
            sys.stdout.write(f"{row.id}\n")
    else:
        sys.stdout.write(
            f"{len(holding)} security exception(s) in effect, none expired\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
