"""Tests for the CI and acceptance targets in the Makefile (TEST 7, ARCHITECTURE 15).

`make ci` itself is never run here: it needs Docker, a browser and every other task's
targets. The ordering test parses the recipe. The behaviour tests run single targets
with `UV_RUN`, `PNPM_WEB` and `WEB_DIST` pointed at stand-ins, so they need no Docker,
no build and no network.
"""

import os
import re
import shlex
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MAKEFILE = REPO_ROOT / "Makefile"

# ARCHITECTURE 15, "CI gates, in order", with the steps that DELIVERY T0.6.5 names.
CI_STEPS = [
    "check-gitignore",
    "lint",
    "lint-infra",
    "typecheck",
    "boundaries",
    "test-unit",
    "test-property",
    "test-contract",
    "test-int",
    "scan",
    "build",
    "check-design-bundle",
    "check-style-injection",
    "test-e2e",
    "at_report",
]


def _recipe(target: str) -> list[str]:
    """Return the recipe lines of `target`, without the leading tab."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    start = next(
        index for index, line in enumerate(lines) if re.match(rf"{target}:(?!=)", line)
    )
    recipe: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("\t"):
            recipe.append(line.lstrip("\t"))
        elif line.strip() and not line.startswith("#"):
            break
    return recipe


def _step(line: str) -> str:
    """Name the gate that a `ci` recipe line runs."""
    sub_make = re.fullmatch(r"\$\(MAKE\) --no-print-directory ([\w-]+)", line)
    if sub_make:
        return sub_make.group(1)
    script = re.search(r"/(\w+)\.py\b", line)
    assert script, f"unrecognised ci step: {line!r}"
    return script.group(1)


def _stand_in(path: Path, status: int) -> Path:
    """Write a script that logs its arguments and exits with `status`."""
    log = path.with_suffix(".log")
    path.write_text(
        f'#!/bin/sh\necho "$*" >> {shlex.quote(str(log))}\nexit {status}\n',
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _calls(stand_in: Path) -> list[str]:
    log = stand_in.with_suffix(".log")
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _make(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed executable, arguments from the tests
        ["make", "--no-print-directory", "-C", str(REPO_ROOT), *args],  # noqa: S607
        env={key: value for key, value in os.environ.items() if key != "MAKEFLAGS"},
        capture_output=True,
        text=True,
        check=False,
    )


# --- make ci ---


def test_ci_runs_the_gates_in_architecture_15_order():
    steps = [_step(line) for line in _recipe("ci")]

    assert steps == CI_STEPS


def test_ci_stops_at_the_first_failure():
    """Make stops on the first failing line, but only when no line is ignored."""
    recipe = _recipe("ci")

    assert not any(line.startswith("-") or "|| true" in line for line in recipe)


def test_ci_checks_the_design_bundle_right_after_the_image_build():
    steps = [_step(line) for line in _recipe("ci")]

    assert steps[steps.index("build") + 1] == "check-design-bundle"


def test_ci_checks_style_injection_right_after_the_design_bundle():
    steps = [_step(line) for line in _recipe("ci")]

    assert steps[steps.index("check-design-bundle") + 1] == "check-style-injection"


def test_ci_writes_the_acceptance_report_last():
    assert "at_report.py" in _recipe("ci")[-1]


# --- make up, make dev, make lint-infra (ruling T30) ---


@pytest.mark.parametrize(
    ("target", "compose"), [("up", "$(PROD_COMPOSE)"), ("dev", "$(DEV_COMPOSE)")]
)
def test_stack_targets_check_secret_access_before_they_start(target, compose):
    """Docker Desktop hides unreadable secrets, so the check must run first."""
    check = "python3 infra/scripts/check_secret_access.py"
    assert _recipe(target) == [
        f"{compose} config --format json | {check}",
        f"{compose} up -d --wait",
    ]


def test_lint_infra_checks_both_stacks_from_the_example_env_files():
    recipe = " ".join(_recipe("lint-infra"))

    assert recipe.count("| python3 infra/scripts/check_compose_policy.py") == 2
    assert "--env-file infra/compose/env/prod.env.example" in recipe
    assert "--env-file infra/compose/env/dev.env.example" in recipe
    assert "-f infra/compose/compose.dev.yaml config --format json" in recipe


# --- make test-property, test-ai, test-recovery, test-perf ---


@pytest.mark.parametrize(
    ("target", "folder"),
    [
        ("test-property", "tests/property"),
        ("test-ai", "tests/ai_eval"),
        ("test-recovery", "tests/recovery"),
        ("test-perf", "tests/perf"),
    ],
)
class TestFolderTargets:
    def test_runs_its_folder(self, tmp_path, target, folder):
        uv = _stand_in(tmp_path / "uv", 0)

        result = _make(target, f"UV_RUN={uv}")

        assert result.returncode == 0, result.stderr
        assert _calls(uv) == [f"pytest {folder}"]

    def test_accepts_no_tests_collected(self, tmp_path, target, folder):
        uv = _stand_in(tmp_path / "uv", 5)

        result = _make(target, f"UV_RUN={uv}")

        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize("status", [1, 2, 3, 4])
    def test_fails_when_pytest_fails(self, tmp_path, target, folder, status):
        uv = _stand_in(tmp_path / "uv", status)

        result = _make(target, f"UV_RUN={uv}")

        assert result.returncode != 0


def test_the_empty_test_folders_are_python_packages():
    for folder in ("property", "ai_eval", "recovery", "perf"):
        assert (REPO_ROOT / "backend" / "tests" / folder / "__init__.py").is_file()


# --- make test-at ---


def _test_at(
    tmp_path: Path, pytest_status: int, playwright_status: int, *args: str
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    uv = _stand_in(tmp_path / "uv", pytest_status)
    pnpm = _stand_in(tmp_path / "pnpm", playwright_status)
    result = _make("test-at", f"UV_RUN={uv}", f"PNPM_WEB={pnpm}", *args)
    return result, uv, pnpm


def test_test_at_runs_the_scenario_at_both_levels(tmp_path):
    result, uv, pnpm = _test_at(tmp_path, 0, 0, "ID=AT-07")

    assert result.returncode == 0, result.stderr
    assert _calls(uv) == ["pytest --at AT-07"]
    assert _calls(pnpm) == ["exec playwright test --grep @AT-07 --pass-with-no-tests"]


def test_test_at_accepts_no_python_tests(tmp_path):
    result, _uv, pnpm = _test_at(tmp_path, 5, 0, "ID=AT-07")

    assert result.returncode == 0, result.stderr
    assert _calls(pnpm), "the Playwright side must still run"


def test_test_at_fails_when_python_tests_fail(tmp_path):
    result, _uv, pnpm = _test_at(tmp_path, 1, 0, "ID=AT-07")

    assert result.returncode != 0
    assert not _calls(pnpm), "a failed Python run stops before Playwright"


def test_test_at_fails_when_playwright_tests_fail(tmp_path):
    result, _uv, _pnpm = _test_at(tmp_path, 0, 1, "ID=AT-07")

    assert result.returncode != 0


@pytest.mark.parametrize(
    "args", [(), ("ID=",), ("ID=AT-7",), ("ID=at-07",), ("ID=AT-07;ls",)]
)
def test_test_at_needs_a_well_formed_id(tmp_path, args):
    result, uv, pnpm = _test_at(tmp_path, 0, 0, *args)

    assert result.returncode != 0
    assert "AT-" in result.stderr
    assert not _calls(uv)
    assert not _calls(pnpm)


# --- make check-design-bundle (DS-20) ---


def _dist(tmp_path: Path, *, guide: bool) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>\n")
    script = 'console.log("main", "data-design-token");\n'
    if guide:
        script += 'h("main", {"data-design-guide": !0});\n'
    (dist / "assets" / "index-abc123.js").write_text(script)
    return dist


def _check_bundle(tmp_path: Path, dist: Path, build_status: int = 0):
    pnpm = _stand_in(tmp_path / "pnpm", build_status)
    result = _make("check-design-bundle", f"PNPM_WEB={pnpm}", f"WEB_DIST={dist}")
    return result, pnpm


def test_check_design_bundle_builds_then_passes_a_clean_bundle(tmp_path):
    result, pnpm = _check_bundle(tmp_path, _dist(tmp_path, guide=False))

    assert result.returncode == 0, result.stderr
    assert _calls(pnpm) == ["build"]


def test_check_design_bundle_fails_when_the_guide_is_in_the_bundle(tmp_path):
    result, _pnpm = _check_bundle(tmp_path, _dist(tmp_path, guide=True))

    assert result.returncode != 0
    assert "data-design-guide" in result.stderr + result.stdout
    assert "index-abc123.js" in result.stderr + result.stdout


def test_check_design_bundle_finds_the_marker_in_any_file_type(tmp_path):
    dist = _dist(tmp_path, guide=False)
    (dist / "assets" / "chunk.map").write_text('{"x": "data-design-guide"}')

    result, _pnpm = _check_bundle(tmp_path, dist)

    assert result.returncode != 0


def test_check_design_bundle_fails_when_the_build_fails(tmp_path):
    result, _pnpm = _check_bundle(
        tmp_path, _dist(tmp_path, guide=False), build_status=1
    )

    assert result.returncode != 0


def test_check_design_bundle_fails_when_the_build_wrote_nothing(tmp_path):
    result, _pnpm = _check_bundle(tmp_path, tmp_path / "no-such-dist")

    assert result.returncode != 0
    assert "index.html" in result.stderr + result.stdout


def test_check_design_bundle_fails_on_an_empty_dist(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()

    result, _pnpm = _check_bundle(tmp_path, dist)

    assert result.returncode != 0
