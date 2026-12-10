"""Tests for the acceptance-tag pytest plugin (TEST 4.3, tests/plugins/acceptance.py).

Each test runs a real pytest in a temporary project, so it checks what a user sees:
which tests run, what is printed, and the exit status.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.plugins import acceptance

BACKEND_DIR = Path(__file__).resolve().parents[2]

SAMPLE = """
    import pytest

    @pytest.mark.at("AT-07")
    def test_seven():
        pass

    @pytest.mark.at("AT-08")
    @pytest.mark.at("AT-09")
    def test_eight_and_nine():
        pass

    @pytest.mark.at("AT-07")
    class TestGroup:
        def test_inherits_seven(self):
            pass

        @pytest.mark.at("AT-10")
        def test_adds_ten(self):
            pass

    def test_untagged():
        pass
"""


def _pytest(
    project: Path, *args: str, source: str = SAMPLE
) -> subprocess.CompletedProcess[str]:
    (project / "test_sample.py").write_text(textwrap.dedent(source), encoding="utf-8")
    (project / "pytest.ini").write_text("[pytest]\naddopts = --strict-markers\n")
    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR)}
    return subprocess.run(  # noqa: S603 - fixed executable and arguments, no shell
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "tests.plugins.acceptance",
            *args,
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.strip()]


def test_without_options_every_test_runs(tmp_path):
    result = _pytest(tmp_path, "-q")

    assert result.returncode == 0, result.stdout
    assert "5 passed" in result.stdout


def test_at_keeps_only_the_tests_that_carry_the_id(tmp_path):
    result = _pytest(tmp_path, "-v", "--at", "AT-07")

    assert result.returncode == 0, result.stdout
    assert "test_seven PASSED" in result.stdout
    assert "test_inherits_seven PASSED" in result.stdout
    # The class tag covers the whole class, so its second test runs too.
    assert "test_adds_ten PASSED" in result.stdout
    assert "test_eight_and_nine" not in result.stdout
    assert "test_untagged" not in result.stdout
    assert "3 passed, 2 deselected" in result.stdout


def test_a_test_may_carry_several_ids(tmp_path):
    result = _pytest(tmp_path, "-v", "--at", "AT-09")

    assert result.returncode == 0, result.stdout
    assert "test_eight_and_nine PASSED" in result.stdout
    assert "1 passed" in result.stdout


def test_class_and_function_marks_add_up(tmp_path):
    result = _pytest(tmp_path, "-v", "--at", "AT-10")

    assert "test_adds_ten PASSED" in result.stdout
    assert "test_inherits_seven" not in result.stdout.replace("deselected", "")


def test_an_id_with_no_test_says_so_and_runs_nothing(tmp_path):
    result = _pytest(tmp_path, "-q", "--at", "AT-31")

    assert result.returncode == 5  # pytest's "no tests collected"
    assert "AT-31" in result.stdout
    assert "no test carries" in result.stdout
    assert "passed" not in result.stdout


def test_a_malformed_id_is_a_usage_error(tmp_path):
    result = _pytest(tmp_path, "-q", "--at", "AT-7")

    assert result.returncode == 4  # pytest's usage error
    assert "AT-7" in result.stderr
    assert "passed" not in result.stdout


def test_at_list_prints_each_id_once_and_runs_nothing(tmp_path):
    result = _pytest(tmp_path, "--collect-only", "-q", "--at-list")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lines(result)[:4] == ["AT-07", "AT-08", "AT-09", "AT-10"]
    assert "passed" not in result.stdout
    assert "::" not in result.stdout


def test_at_list_implies_collect_only(tmp_path):
    source = (
        SAMPLE + '\n    def test_would_leave_a_file():\n        open("ran.txt", "w")\n'
    )

    result = _pytest(tmp_path, "-q", "--at-list", source=source)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "ran.txt").exists()
    assert "AT-07" in _lines(result)


def test_at_list_with_no_tagged_test_prints_no_ids_and_succeeds(tmp_path):
    result = _pytest(
        tmp_path,
        "--collect-only",
        "-q",
        "--at-list",
        source="def test_untagged():\n    pass\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert not [line for line in _lines(result) if line.startswith("AT-")]


def test_at_list_fails_when_collection_fails(tmp_path):
    result = _pytest(
        tmp_path,
        "--collect-only",
        "-q",
        "--at-list",
        source="import not_a_module\n",
    )

    assert result.returncode != 0


def test_at_and_at_list_cannot_be_combined(tmp_path):
    result = _pytest(tmp_path, "-q", "--at", "AT-07", "--at-list")

    assert result.returncode == 4
    assert "--at" in result.stderr


def test_a_malformed_mark_fails_collection_instead_of_going_untagged(tmp_path):
    source = 'import pytest\n\n@pytest.mark.at("AT-7")\ndef test_x():\n    pass\n'

    result = _pytest(tmp_path, "-q", source=source)

    assert result.returncode == 4
    assert "test_x" in result.stderr
    assert "passed" not in result.stdout


# --- the validators, in process ---


@pytest.mark.parametrize("good", ["AT-01", "AT-07", "AT-52"])
def test_validate_at_id_accepts_scenario_ids(good):
    assert acceptance.validate_at_id(good) == good


@pytest.mark.parametrize(
    "bad",
    [
        "AT-7",
        "at-07",
        "AT-077",
        "07",
        "",
        "AT-07 ",
        " AT-07",
        "AT-07\n",
        "AT-0a",
        7,
        None,
    ],
)
def test_validate_at_id_rejects_everything_else(bad):
    with pytest.raises(ValueError, match="AT-07"):
        acceptance.validate_at_id(bad)


def test_ids_from_marks_reads_one_id_per_mark():
    marks = [pytest.mark.at("AT-07").mark, pytest.mark.at("AT-09").mark]

    assert acceptance.ids_from_marks(marks) == ["AT-07", "AT-09"]


@pytest.mark.parametrize(
    "mark",
    [
        pytest.mark.at(),
        pytest.mark.at("AT-07", "AT-08"),
        pytest.mark.at(id="AT-07"),
        pytest.mark.at("AT-7"),
        pytest.mark.at(7),
    ],
    ids=["no-id", "two-ids", "keyword-id", "malformed-id", "number"],
)
def test_ids_from_marks_rejects_a_malformed_mark(mark):
    with pytest.raises(ValueError, match="AT-07"):
        acceptance.ids_from_marks([mark.mark])
