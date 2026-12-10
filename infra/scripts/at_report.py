"""Report the acceptance scenarios that are due but have no tagged test (TEST 4.3).

Usage: python infra/scripts/at_report.py [--map FILE] [--backend DIR] [--e2e DIR]

`backend/tests/acceptance_map.toml` says which milestone owns each AT-xx scenario and
which milestones are complete. A scenario is due when its milestone is complete. It is
covered when a test carries its ID:

* Python: `@pytest.mark.at("AT-07")`, listed by
  `pytest --collect-only -q -p tests.plugins.acceptance --at-list`.
* Playwright: `@AT-07` in a test title in `apps/web/e2e/**/*.spec.ts`.

The report fails closed. Exit status 1 means a due scenario has no test, a test carries
an ID that is not in the map, the map is missing or malformed, or pytest could not
collect the tests. Run it with the backend environment
(`uv run --directory backend python ...`) so that pytest is importable. Standard library
only.
"""

import argparse
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAP = REPO_ROOT / "backend" / "tests" / "acceptance_map.toml"
DEFAULT_BACKEND = REPO_ROOT / "backend"
DEFAULT_E2E = REPO_ROOT / "apps" / "web" / "e2e"

AT_ID = re.compile(r"AT-\d{2}")
MILESTONE = re.compile(r"M[0-6]")
# `pytest --at-list` prints one ID per line. Anything else in the output is ignored.
AT_LINE = re.compile(r"^(AT-\d+)$", re.MULTILINE)
# A Playwright tag. `\d+` (not two digits) so that a typo like `@AT-7` is caught as
# an unknown tag.
PLAYWRIGHT_TAG = re.compile(r"@(AT-\d+)\b")
# How much of a failed pytest run to show.
OUTPUT_TAIL_LINES = 20


class AcceptanceMapError(Exception):
    """The acceptance map is missing, is not valid TOML, or has the wrong shape."""


class TagCollectionError(Exception):
    """pytest could not list the acceptance tags."""


def _checked(map_: Mapping[str, Any]) -> tuple[list[str], dict[str, str]]:
    """Return the completed milestones and the scenario owners, or raise."""
    completed = map_.get("completed")
    if not isinstance(completed, list) or not all(
        isinstance(m, str) and MILESTONE.fullmatch(m) for m in completed
    ):
        raise AcceptanceMapError('`completed` must be a list of milestones like ["M0"]')
    scenarios = map_.get("scenarios")
    if not isinstance(scenarios, dict) or not scenarios:
        raise AcceptanceMapError("`[scenarios]` must be a table of AT-xx = milestone")
    for scenario, milestone in scenarios.items():
        if not AT_ID.fullmatch(str(scenario)):
            raise AcceptanceMapError(f"{scenario!r} is not a scenario ID like AT-07")
        if not isinstance(milestone, str) or not MILESTONE.fullmatch(milestone):
            raise AcceptanceMapError(
                f"{scenario} has no milestone like M1: {milestone!r}"
            )
    return list(completed), dict(scenarios)


def load_map(path: Path) -> dict[str, Any]:
    """Read and check the acceptance map."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise AcceptanceMapError(f"cannot read {path}: {error.strerror}") from error
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise AcceptanceMapError(f"{path} is not valid TOML: {error}") from error
    _checked(data)
    return data


def missing_scenarios(map_: Mapping[str, Any], tagged: set[str]) -> list[str]:
    """Return the AT IDs of completed milestones that no test carries, sorted."""
    completed, scenarios = _checked(map_)
    return sorted(
        scenario
        for scenario, milestone in scenarios.items()
        if milestone in completed and scenario not in tagged
    )


def unknown_tags(map_: Mapping[str, Any], tagged: set[str]) -> list[str]:
    """Return the tagged IDs that are not in the map, sorted (they may be typos)."""
    _, scenarios = _checked(map_)
    return sorted(tagged - set(scenarios))


def parse_at_list(output: str) -> set[str]:
    """Return the IDs in the output of `pytest --at-list`."""
    return set(AT_LINE.findall(output))


def python_tags(backend: Path) -> set[str]:
    """Return the IDs that Python tests carry, listed by the pytest plugin."""
    command = [
        sys.executable,
        "-m",
        "pytest",
        "--collect-only",
        "-q",
        "-p",
        "tests.plugins.acceptance",
        "--at-list",
    ]
    result = subprocess.run(  # noqa: S603 - fixed executable and arguments, no shell
        command, cwd=backend, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        tail = "\n".join(
            (result.stdout + result.stderr).splitlines()[-OUTPUT_TAIL_LINES:]
        )
        raise TagCollectionError(
            "pytest could not list the acceptance tags "
            f"(exit status {result.returncode}):\n{tail}"
        )
    return parse_at_list(result.stdout)


def playwright_tags(e2e: Path) -> set[str]:
    """Return the IDs that Playwright specs carry, from `@AT-nn` in their titles."""
    tags: set[str] = set()
    if e2e.is_dir():
        for spec in sorted(e2e.rglob("*.spec.ts")):
            tags.update(PLAYWRIGHT_TAG.findall(spec.read_text(encoding="utf-8")))
    return tags


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--map", type=Path, default=DEFAULT_MAP, help="acceptance_map.toml"
    )
    parser.add_argument(
        "--backend", type=Path, default=DEFAULT_BACKEND, help="backend directory"
    )
    parser.add_argument(
        "--e2e", type=Path, default=DEFAULT_E2E, help="Playwright e2e directory"
    )
    args = parser.parse_args(argv)

    try:
        map_ = load_map(args.map)
        tagged = python_tags(args.backend) | playwright_tags(args.e2e)
        missing = missing_scenarios(map_, tagged)
        unknown = unknown_tags(map_, tagged)
    except (AcceptanceMapError, TagCollectionError) as error:
        sys.stderr.write(f"at_report: {error}\n")
        return 1

    completed, scenarios = _checked(map_)
    due = [s for s, m in scenarios.items() if m in completed]
    done = ", ".join(completed) or "none"
    sys.stdout.write(
        f"Acceptance scenarios: {len(scenarios)} mapped, {len(due)} due "
        f"(completed milestones: {done}), {len(tagged)} tagged.\n"
    )
    if missing:
        sys.stdout.write(f"Due scenarios with no tagged test ({len(missing)}):\n")
        for scenario in missing:
            sys.stdout.write(f"  {scenario} ({scenarios[scenario]})\n")
    if unknown:
        sys.stdout.write(f"Tags that are not in {args.map.name} ({len(unknown)}):\n")
        for scenario in unknown:
            sys.stdout.write(f"  {scenario}\n")
    return 1 if missing or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
