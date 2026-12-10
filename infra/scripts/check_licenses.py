"""Fail if a shipped Python or npm package has an AGPL licence (SR-29).

Usage: python3 infra/scripts/check_licenses.py --pip FILE --pnpm FILE

FILE holds the JSON that `pip-licenses --from=mixed --format=json` and
`pnpm -r licenses list --prod --json` print. The check fails closed: an empty
report, a report that is not JSON, one of an unexpected shape and a missing file
all give exit status 1, so a tool that failed or printed nothing can never pass
as a clean licence list. Standard library only.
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
        if not isinstance(name, str) or not isinstance(licence, str):
            raise LicenceReportError(f"{tool} entry has no Name or License: {entry!r}")
        packages.append((f"{name} {entry.get('Version', '')}".strip(), licence))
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
            # The group key and the entry can differ, so test both.
            text_to_test = f"{group} {licence if isinstance(licence, str) else ''}"
            packages.append((f"{entry['name']} {suffix}".strip(), text_to_test.strip()))
    if not packages:
        raise LicenceReportError(f"{tool} listed no packages")
    return packages


def _scan(pip_text: str, pnpm_text: str) -> tuple[list[str], int, int]:
    pip_packages = _pip_packages(pip_text)
    pnpm_packages = _pnpm_packages(pnpm_text)
    findings = [
        f"{name} (Python): {licence}"
        for name, licence in pip_packages
        if AGPL.search(licence)
    ] + [
        f"{name} (npm): {licence}"
        for name, licence in pnpm_packages
        if AGPL.search(licence)
    ]
    return findings, len(pip_packages), len(pnpm_packages)


def find_agpl(pip_json: str, pnpm_json: str) -> list[str]:
    """Return one message per AGPL package.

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
        description="Fail on AGPL licences in shipped packages."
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
            "licence check failed: AGPL packages are not allowed (SR-29)\n"
        )
        for finding in findings:
            sys.stderr.write(f"  {finding}\n")
        return 1
    sys.stdout.write(
        f"licence check passed: {python_count} Python and {npm_count} npm "
        "packages, no AGPL\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
