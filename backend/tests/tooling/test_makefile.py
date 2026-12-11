"""Tests for the CI and acceptance targets in the Makefile (TEST 7, ARCHITECTURE 15).

`make ci` itself is never run here: it needs Docker, a browser and every other task's
targets. The ordering test parses the recipe. The behaviour tests run single targets
with `UV_RUN`, `PNPM_WEB` and `WEB_DIST` pointed at stand-ins, so they need no Docker,
no build and no network.
"""

import json
import os
import re
import shlex
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.tooling.test_compose_policy import valid_config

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

STACKS = [("up", "PROD_COMPOSE"), ("dev", "DEV_COMPOSE")]


def _start_stack(
    tmp_path: Path, target: str, variable: str, config: dict[str, Any]
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run `make up` or `make dev` with a stand-in for docker compose.

    The stand-in logs its arguments and prints `config` for `config --format json`.
    The real check_secret_access.py and check_compose_policy.py read that config, so
    the test shows whether a violation stops the recipe before `up`.
    """
    log = tmp_path / "calls.log"
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    compose = _logged_stand_in(
        tmp_path / "compose",
        log,
        "compose",
        f'case "$1" in\n  config) cat {shlex.quote(str(config_file))} ;;\nesac',
    )
    result = _make(target, f"{variable}={compose}")
    return result, _calls_in(log)


@pytest.mark.parametrize(("target", "variable"), STACKS)
def test_stack_targets_check_the_config_twice_then_start(tmp_path, target, variable):
    """One render feeds both checks (M-1): the same bytes, so no gap between them."""
    result, calls = _start_stack(tmp_path, target, variable, valid_config())

    assert result.returncode == 0, result.stderr
    assert calls == ["compose config --format json", "compose up -d --wait"]
    assert "check_secret_access: every service can read its secrets" in result.stdout
    assert "check_compose_policy: no violations" in result.stdout


@pytest.mark.parametrize(("target", "variable"), STACKS)
def test_stack_targets_stop_before_up_on_a_policy_violation(tmp_path, target, variable):
    """KANAKKU_BIND_ADDRESS=0.0.0.0 in the real env file must not start the stack."""
    config = valid_config()
    config["services"]["caddy"]["ports"][0]["host_ip"] = "0.0.0.0"  # noqa: S104

    result, calls = _start_stack(tmp_path, target, variable, config)

    assert result.returncode != 0
    assert "caddy: port 443->8443 binds to 0.0.0.0" in result.stderr
    assert calls == ["compose config --format json"]


@pytest.mark.parametrize(("target", "variable"), STACKS)
def test_stack_targets_pin_the_host_ports_to_443_and_80(tmp_path, target, variable):
    config = valid_config()
    config["services"]["caddy"]["ports"].append(
        {"target": 8443, "published": "9443", "host_ip": "127.0.0.1"}
    )

    result, calls = _start_stack(tmp_path, target, variable, config)

    assert result.returncode != 0
    assert "caddy: publishes host port 9443, which is not expected" in result.stderr
    assert calls == ["compose config --format json"]


@pytest.mark.parametrize(("target", "variable"), STACKS)
def test_stack_targets_stop_before_up_when_a_secret_is_unreadable(
    tmp_path, target, variable
):
    """Docker Desktop hides unreadable secrets, so the check must run first."""
    secret = tmp_path / "app_encryption_key"
    secret.write_text("1:x\n", encoding="utf-8")
    secret.chmod(0o600)
    config = valid_config()
    config["secrets"] = {"app_encryption_key": {"file": str(secret)}}
    config["services"]["api"]["secrets"] = [{"source": "app_encryption_key"}]

    result, calls = _start_stack(tmp_path, target, variable, config)

    assert result.returncode != 0
    assert "cannot read secret app_encryption_key" in result.stderr
    assert calls == ["compose config --format json"]


def test_lint_infra_checks_every_stack_from_the_example_env_files():
    recipe = " ".join(_recipe("lint-infra"))

    assert recipe.count("| python3 infra/scripts/check_compose_policy.py") == 3
    assert "--env-file infra/compose/env/prod.env.example" in recipe
    assert "--env-file infra/compose/env/dev.env.example" in recipe
    assert "-f infra/compose/compose.dev.yaml config --format json" in recipe
    assert "--env-file infra/compose/env/e2e.env.example" in recipe
    assert "-f infra/compose/compose.e2e.yaml config --format json" in recipe


def test_lint_infra_pins_the_host_ports_of_every_stack():
    """G8b: production and development publish 443 and 80; e2e publishes 9443, 9080."""
    checks = [
        line
        for line in _recipe("lint-infra")
        if "python3 infra/scripts/check_compose_policy.py" in line
    ]

    arguments = [line.split("check_compose_policy.py", 1)[1].strip() for line in checks]
    assert arguments == [
        "--ports 443,80",
        "--ports 443,80",
        "--ports 9443,9080",
    ]


# --- make revoke-sessions (SECURITY 8, incident step 1) ---


def test_revoke_sessions_runs_the_admin_command_in_the_production_migrate_service():
    """`make -n` prints the recipe without running it, so the test needs no Docker."""
    result = _make("-n", "revoke-sessions")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "docker compose -p kanakku-prod --env-file infra/compose/env/prod.env "
        "-f infra/compose/compose.yaml run --rm migrate kanakku-cli revoke-sessions"
    ]


def test_revoke_sessions_runs_exactly_one_compose_command(tmp_path):
    log = tmp_path / "calls.log"
    compose = _logged_stand_in(tmp_path / "compose", log, "compose")

    result = _make("revoke-sessions", f"PROD_COMPOSE={compose}")

    assert result.returncode == 0, result.stderr
    assert _calls_in(log) == ["compose run --rm migrate kanakku-cli revoke-sessions"]


def test_revoke_sessions_fails_when_the_command_fails(tmp_path):
    compose = _logged_stand_in(
        tmp_path / "compose", tmp_path / "calls.log", "compose", "exit 1"
    )

    result = _make("revoke-sessions", f"PROD_COMPOSE={compose}")

    assert result.returncode != 0


def test_help_lists_revoke_sessions():
    result = _make("help")

    assert "revoke-sessions" in result.stdout
    assert "Revoke every session" in result.stdout


# --- make test-e2e (TEST 4.3, ruling T32) ---

E2E_EXAMPLE = REPO_ROOT / "infra" / "compose" / "env" / "e2e.env.example"


def _logged_stand_in(path: Path, log: Path, name: str, body: str = "exit 0") -> Path:
    """Write a script that logs `<name> <args>` to the shared `log`, then runs body."""
    path.write_text(
        f'#!/bin/sh\necho "{name} $*" >> {shlex.quote(str(log))}\n{body}\n',
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _test_e2e(
    tmp_path: Path,
    *,
    config: dict[str, object] | None = None,
    make_status: int = 0,
    up_status: int = 0,
    playwright_status: int = 0,
) -> tuple[subprocess.CompletedProcess[str], list[str], Path]:
    """Run `make test-e2e` with stand-ins for make, docker compose and pnpm.

    Every stand-in logs to one file, so the log shows the order of the steps. The
    compose stand-in also logs the KANAKKU_SECRETS_GID it was given, and prints
    `config` for `config --format json`, which the real check_secret_access.py reads.
    """
    log = tmp_path / "calls.log"
    config_file = tmp_path / "config.json"
    config_file.write_text(
        json.dumps(config or {"name": "kanakku-e2e", "services": {}}), encoding="utf-8"
    )
    make = _logged_stand_in(tmp_path / "make", log, "make", f"exit {make_status}")
    compose = _logged_stand_in(
        tmp_path / "compose",
        log,
        "compose",
        f'echo "  gid=$KANAKKU_SECRETS_GID" >> {shlex.quote(str(log))}\n'
        f'case "$1" in\n'
        f"  config) cat {shlex.quote(str(config_file))} ;;\n"
        f"  up) exit {up_status} ;;\n"
        f"esac",
    )
    pnpm = _logged_stand_in(
        tmp_path / "pnpm",
        log,
        "pnpm",
        'echo "  KANAKKU_E2E_COMPOSE=$KANAKKU_E2E_COMPOSE"'
        f" >> {shlex.quote(str(log))}\n"
        f"exit {playwright_status}",
    )
    env_file = tmp_path / "e2e.env"
    result = _make(
        "test-e2e",
        f"MAKE={make}",
        f"E2E_COMPOSE={compose}",
        f"PNPM_WEB={pnpm}",
        f"E2E_ENV_FILE={env_file}",
    )
    return result, _calls_in(log), env_file


def _calls_in(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_test_e2e_runs_its_steps_in_order(tmp_path):
    result, calls, _env_file = _test_e2e(tmp_path)

    assert result.returncode == 0, result.stderr
    gid = f"  gid={os.getgid()}"
    compose = str(tmp_path / "compose")
    assert calls == [
        "make --no-print-directory setup-secrets ENV=test",
        "make --no-print-directory build",
        "compose config --format json",
        gid,
        "compose up -d --wait --wait-timeout 300",
        gid,
        "pnpm exec playwright test",
        f"  KANAKKU_E2E_COMPOSE={compose}",
        "compose down -v --remove-orphans",
        gid,
    ]


def test_test_e2e_tears_the_stack_down_when_a_test_fails(tmp_path):
    result, calls, _env_file = _test_e2e(tmp_path, playwright_status=1)

    assert result.returncode != 0
    assert "pnpm exec playwright test" in calls
    assert calls[-2] == "compose down -v --remove-orphans"


def test_test_e2e_tears_the_stack_down_when_it_does_not_start(tmp_path):
    result, calls, _env_file = _test_e2e(tmp_path, up_status=1)

    assert result.returncode != 0
    assert not any(call.startswith("pnpm") for call in calls)
    assert calls[-2] == "compose down -v --remove-orphans"


def test_test_e2e_starts_nothing_when_a_service_cannot_read_a_secret(tmp_path):
    secret = tmp_path / "app_encryption_key"
    secret.write_text("1:x\n", encoding="utf-8")
    secret.chmod(0o600)
    config: dict[str, object] = {
        "name": "kanakku-e2e",
        "secrets": {"app_encryption_key": {"file": str(secret)}},
        "services": {
            "api": {
                "user": "10001:10001",
                "secrets": [{"source": "app_encryption_key"}],
            }
        },
    }

    result, calls, _env_file = _test_e2e(tmp_path, config=config)

    assert result.returncode != 0
    assert "cannot read secret app_encryption_key" in result.stderr
    started = ("compose up", "compose down", "pnpm")
    assert not any(call.startswith(started) for call in calls)


def test_test_e2e_stops_before_the_stack_when_a_preparation_fails(tmp_path):
    result, calls, _env_file = _test_e2e(tmp_path, make_status=1)

    assert result.returncode != 0
    assert calls == ["make --no-print-directory setup-secrets ENV=test"]


def test_test_e2e_copies_the_env_example_on_every_run(tmp_path):
    env_file = tmp_path / "e2e.env"
    env_file.write_text("KANAKKU_HOSTNAME=stale.localhost\n", encoding="utf-8")

    result, _calls, env_file = _test_e2e(tmp_path)

    assert result.returncode == 0, result.stderr
    assert env_file.read_text(encoding="utf-8") == E2E_EXAMPLE.read_text(
        encoding="utf-8"
    )


def test_test_e2e_names_its_own_compose_project():
    """G8b: every command of the e2e stack names kanakku-e2e and both compose files."""
    line = next(
        line
        for line in MAKEFILE.read_text(encoding="utf-8").splitlines()
        if line.startswith("E2E_COMPOSE :=")
    )

    assert line.split(":=", 1)[1].split() == [
        "docker",
        "compose",
        "-p",
        "kanakku-e2e",
        "--env-file",
        "$(E2E_ENV_FILE)",
        "-f",
        "infra/compose/compose.yaml",
        "-f",
        "infra/compose/compose.e2e.yaml",
    ]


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
