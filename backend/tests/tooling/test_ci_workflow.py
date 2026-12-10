"""Checks on .github/workflows/ci.yml (ARCHITECTURE 15, SR-29, SEC-11).

The repository has no YAML parser among its dependencies (SR-29 asks for as few as
possible), so these tests read the workflow as text. The file keeps a plain layout
(two-space indents, one `run` per step) so that they can.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
README = REPO_ROOT / "README.md"

# The jobs and the make gates each one runs, in order (TEST 7, DELIVERY T0.6.5).
JOB_GATES = {
    "checks": [
        "check-gitignore",
        "lint",
        "lint-infra",
        "typecheck",
        "boundaries",
        "test-unit",
        "test-property",
        "test-contract",
    ],
    "integration": ["test-int"],
    "security": ["scan"],
    "e2e": [
        "build",
        "check-design-bundle",
        "check-style-injection",
        "test-e2e",
        "at_report",
    ],
}
# Gates that run the web app or its tools, so they need the web dependencies.
WEB_GATES = {
    "lint",
    "typecheck",
    "test-unit",
    "test-contract",
    "scan",
    "build",
    "check-design-bundle",
    "check-style-injection",
    "test-e2e",
}


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _jobs() -> dict[str, list[str]]:
    """Split the workflow into the lines of each job."""
    lines = _text().splitlines()
    start = lines.index("jobs:") + 1
    jobs: dict[str, list[str]] = {}
    name = ""
    for line in lines[start:]:
        header = re.fullmatch(r"  ([a-z][\w-]*):", line)
        if header:
            name = header.group(1)
            jobs[name] = []
        elif name:
            jobs[name].append(line)
    return jobs


def _run_commands(job: list[str]) -> list[str]:
    """Return each `run` step of a job as one string (block lines joined by newline)."""
    commands: list[str] = []
    index = 0
    while index < len(job):
        match = re.fullmatch(r"(\s+)(?:- )?run: (.*)", job[index])
        if not match:
            index += 1
            continue
        indent, rest = match.groups()
        if rest in {"|", ">"}:
            body: list[str] = []
            index += 1
            while index < len(job) and (
                not job[index].strip() or job[index].startswith(indent + "  ")
            ):
                body.append(job[index].strip())
                index += 1
            commands.append("\n".join(body))
        else:
            commands.append(rest)
            index += 1
    return commands


def _gates(job: list[str]) -> list[str]:
    gates: list[str] = []
    for command in _run_commands(job):
        make = re.fullmatch(r"make ([\w-]+)(?: [A-Z_]+=\S+)*", command)
        if make:
            gates.append(make.group(1))
        elif "infra/scripts/at_report.py" in command:
            gates.append("at_report")
    return gates


def test_the_workflow_runs_on_push_to_dev_and_main_and_on_pull_requests():
    text = _text()

    assert re.search(
        r"^on:\n  push:\n    branches: \[dev, main\]\n  pull_request:", text, re.M
    )


def test_the_workflow_never_uses_pull_request_target():
    assert "pull_request_target" not in _text()


def test_the_workflow_has_exactly_the_four_jobs():
    assert list(_jobs()) == list(JOB_GATES)


@pytest.mark.parametrize("job", JOB_GATES)
def test_each_job_runs_its_gates_in_order(job):
    assert _gates(_jobs()[job]) == JOB_GATES[job]


def test_every_gate_of_make_ci_is_in_a_job_in_the_same_order():
    flattened = [gate for gates in JOB_GATES.values() for gate in gates]
    ci_order = [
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

    assert flattened == ci_order


def test_every_action_is_pinned_by_commit_sha_with_a_version_comment():
    uses = re.findall(r"^\s*(?:- )?uses: (.*)$", _text(), re.M)

    assert uses
    for line in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+(\.\d+){0,2}", line), (
            line
        )


def test_the_workflow_uses_the_four_named_actions():
    actions = set(re.findall(r"uses: ([\w.-]+/[\w.-]+)@", _text()))

    assert actions == {
        "actions/checkout",
        "astral-sh/setup-uv",
        "actions/setup-node",
        "pnpm/action-setup",
    }


def test_the_token_is_read_only_at_the_top_and_in_every_job():
    text = _text()
    assert re.search(r"^permissions: \{\}$", text, re.M)
    for name, job in _jobs().items():
        block = "\n".join(job)
        assert re.search(r"^    permissions:\n      contents: read$", block, re.M), name
    assert "write" not in text.replace("fetch-depth", "")


def test_no_job_reads_a_secret():
    assert "secrets." not in _text()


def test_checkout_does_not_keep_the_token():
    for name, job in _jobs().items():
        block = "\n".join(job)
        assert "persist-credentials: false" in block, name


def test_the_security_job_checks_out_the_whole_history_for_gitleaks():
    assert "fetch-depth: 0" in "\n".join(_jobs()["security"])


@pytest.mark.parametrize("job", JOB_GATES)
def test_web_steps_follow_a_frozen_lockfile_install(job):
    commands = _run_commands(_jobs()[job])
    installs = [
        i for i, c in enumerate(commands) if c == "pnpm install --frozen-lockfile"
    ]
    first_web_step = next(
        (
            i
            for i, c in enumerate(commands)
            if (m := re.match(r"make ([\w-]+)", c)) and m.group(1) in WEB_GATES
        ),
        None,
    )
    if first_web_step is None:
        return
    assert installs, f"{job} has web steps and no frozen-lockfile install"
    assert installs[0] < first_web_step


def test_integration_tests_use_a_bounded_worker_count():
    commands = _run_commands(_jobs()["integration"])

    assert "make test-int TEST_INT_WORKERS=2" in commands
    assert "TEST_INT_WORKERS=auto" not in _text()
    assert "-n auto" not in "\n".join(_run_commands(_jobs()["integration"]))


def test_the_security_job_installs_the_scanners_at_the_tested_versions():
    readme = README.read_text(encoding="utf-8")
    gitleaks = re.search(r"`gitleaks` \(tested with ([\d.]+)\)", readme)
    trivy = re.search(r"`trivy` \(tested with ([\d.]+)\)", readme)
    assert gitleaks
    assert trivy
    job = "\n".join(_jobs()["security"])

    assert f'GITLEAKS_VERSION: "{gitleaks.group(1)}"' in job
    assert f'TRIVY_VERSION: "{trivy.group(1)}"' in job


def test_the_scanner_downloads_are_checked_against_a_pinned_sha256():
    job = "\n".join(_jobs()["security"])

    assert len(re.findall(r'_SHA256: "[0-9a-f]{64}"', job)) == 2
    assert job.count("sha256sum --check --strict") == 2
    # Nothing is piped into a shell, and each archive is checked before it is unpacked.
    assert not re.search(r"\|\s*(?:sudo\s+)?(?:ba)?sh\b", job)
    assert job.index("sha256sum", job.index("gitleaks.tar.gz")) < job.index("tar -xzf")
    last_check = job.rindex("sha256sum --check --strict")
    assert last_check < job.rindex("tar -xzf")
