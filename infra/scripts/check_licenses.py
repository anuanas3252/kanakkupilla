"""Fail if a shipped Python or npm package has an AGPL or an unknown licence (SR-29).

Usage: python3 infra/scripts/check_licenses.py --pip FILE --pnpm FILE

FILE holds the JSON that `pip-licenses --from=mixed --format=json` and
`pnpm -r licenses list --prod --json` print. The check fails closed: an empty
report, a report that is not JSON, one of an unexpected shape and a missing file
all give exit status 1, so a tool that failed or printed nothing can never pass
as a clean licence list. A package whose licence is unknown (UNKNOWN, Unknown, an
empty or missing licence) also fails, because it could be AGPL without saying so.
There is no allowlist: an exemption would need a reviewed per-package entry.
Standard library only.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

# Matches AGPL-3.0, "AGPLv3+" and "GNU Affero General Public License".
# LGPL and GPL do not match.
AGPL = re.compile(r"agpl|affero", re.IGNORECASE)
# pip-licenses prints UNKNOWN and pnpm groups packages under Unknown. A blank licence is
# unknown too, and `_problem` tests for it.
UNKNOWN = re.compile(r"\bunknown\b", re.IGNORECASE)


class LicenceReportError(Exception):
    """A licence report is empty, not JSON, or not the shape the tool prints."""


def _load(text: str, tool: str) -> object:
    if not text.strip():
        raise LicenceReportError(f"{tool} printed nothing")
    try:
        return json.loads(text)
    except ValueError as error:
        raise LicenceReportError(f"{tool} output is not JSON: {error}") from error


def _pip_packages(text: str) -> list[tuple[str, str]]:
    """Return (name and version, licence) for each package pip-licenses reported."""
    tool = "pip-licenses"
    data = _load(text, tool)
    if not isinstance(data, list) or not data:
        raise LicenceReportError(f"{tool} did not report a non-empty list of packages")
    packages: list[tuple[str, str]] = []
    for entry in data:
        if not isinstance(entry, dict):
            raise LicenceReportError(f"{tool} entry is not an object: {entry!r}")
        name, licence = entry.get("Name"), entry.get("License")
        if not isinstance(name, str):
            raise LicenceReportError(f"{tool} entry has no Name: {entry!r}")
        # A missing or null licence is an unknown licence, and it is reported by name.
        packages.append(
            (
                f"{name} {entry.get('Version', '')}".strip(),
                licence if isinstance(licence, str) else "",
            )
        )
    return packages


def _pnpm_packages(text: str) -> list[tuple[str, str]]:
    """Return (name and versions, licence) for each package pnpm reported.

    pnpm groups packages under their licence, like
    {"MIT": [{"name": ..., "versions": [...]}]}.
    """
    tool = "pnpm licenses"
    data = _load(text, tool)
    if not isinstance(data, dict) or not data:
        raise LicenceReportError(
            f"{tool} did not report a non-empty object of licences"
        )
    packages: list[tuple[str, str]] = []
    for group, entries in data.items():
        if not isinstance(entries, list):
            raise LicenceReportError(f"{tool} group {group!r} is not a list")
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                raise LicenceReportError(f"{tool} entry has no name: {entry!r}")
            versions = entry.get("versions")
            suffix = ",".join(versions) if isinstance(versions, list) else ""
            licence = entry.get("license")
            if isinstance(licence, str) and not licence.strip():
                # A blank licence on the entry is unknown, whatever its group says.
                text_to_test = ""
            else:
                # The group key and the entry can differ, so test both.
                text_to_test = f"{group} {licence if isinstance(licence, str) else ''}"
            packages.append((f"{entry['name']} {suffix}".strip(), text_to_test.strip()))
    if not packages:
        raise LicenceReportError(f"{tool} listed no packages")
    return packages


def _problem(licence: str) -> str | None:
    """Return why a licence text cannot ship, or None if it can."""
    if not licence.strip() or UNKNOWN.search(licence):
        return "licence unknown"
    if AGPL.search(licence):
        return "AGPL"
    return None


def _scan(pip_text: str, pnpm_text: str) -> tuple[list[str], int, int]:
    pip_packages = _pip_packages(pip_text)
    pnpm_packages = _pnpm_packages(pnpm_text)
    findings: list[str] = []
    for kind, packages in (("Python", pip_packages), ("npm", pnpm_packages)):
        for name, licence in packages:
            if (problem := _problem(licence)) is not None:
                findings.append(f"{name} ({kind}): {problem}: {licence!r}")
    return findings, len(pip_packages), len(pnpm_packages)


def find_licence_problems(pip_json: str, pnpm_json: str) -> list[str]:
    """Return one message per package that is AGPL or has an unknown licence.

    Raise LicenceReportError for a report that is empty or unusable.
    """
    return _scan(pip_json, pnpm_json)[0]


def _read(path: Path, tool: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise LicenceReportError(
            f"cannot read the {tool} report {path}: {error}"
        ) from error


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail on AGPL or unknown licences in shipped packages."
    )
    parser.add_argument(
        "--pip", type=Path, required=True, help="pip-licenses JSON report"
    )
    parser.add_argument(
        "--pnpm", type=Path, required=True, help="pnpm licenses JSON report"
    )
    args = parser.parse_args(argv)

    try:
        findings, python_count, npm_count = _scan(
            _read(args.pip, "pip-licenses"), _read(args.pnpm, "pnpm licenses")
        )
    except LicenceReportError as error:
        sys.stderr.write(f"licence check failed: {error}\n")
        return 1
    if findings:
        sys.stderr.write(
            "licence check failed: AGPL and unknown licences are not allowed (SR-29)\n"
        )
        for finding in findings:
            sys.stderr.write(f"  {finding}\n")
        return 1
    sys.stdout.write(
        f"licence check passed: {python_count} Python and {npm_count} npm "
        "packages, none AGPL, none unknown\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
