"""Tests for infra/scripts/at_report.py, the acceptance coverage report (TEST 4.3).

The report must fail closed: a completed milestone with an untagged scenario, a map that
is missing or malformed, and a pytest collection that fails are all failures.
"""

import re
import shutil
import tomllib
from pathlib import Path

import at_report
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MAP_PATH = REPO_ROOT / "backend" / "tests" / "acceptance_map.toml"
DELIVERY = REPO_ROOT / "documents" / "DELIVERY.md"

SMALL_MAP = {
    "completed": ["M1"],
    "scenarios": {
        "AT-01": "M1",
        "AT-02": "M1",
        "AT-03": "M1",
        "AT-05": "M2",
        "AT-06": "M2",
    },
}


def _write_map(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _stub_tags(monkeypatch: pytest.MonkeyPatch, python: set[str]) -> None:
    monkeypatch.setattr(at_report, "python_tags", lambda _backend: set(python))


# --- missing_scenarios ---


def test_missing_scenarios_only_for_completed_milestones():
    missing = at_report.missing_scenarios(SMALL_MAP, {"AT-01"})

    assert missing == ["AT-02", "AT-03"]
    assert "AT-05" not in missing
    assert "AT-06" not in missing


def test_missing_scenarios_is_empty_when_every_due_scenario_is_tagged():
    assert at_report.missing_scenarios(SMALL_MAP, {"AT-01", "AT-02", "AT-03"}) == []


def test_missing_scenarios_is_empty_when_the_completed_milestone_owns_none():
    map_ = {"completed": ["M0"], "scenarios": SMALL_MAP["scenarios"]}

    assert at_report.missing_scenarios(map_, set()) == []


def test_missing_scenarios_covers_every_completed_milestone():
    map_ = {"completed": ["M1", "M2"], "scenarios": SMALL_MAP["scenarios"]}

    assert at_report.missing_scenarios(map_, {"AT-02"}) == [
        "AT-01",
        "AT-03",
        "AT-05",
        "AT-06",
    ]


def test_missing_scenarios_is_sorted_by_id():
    map_ = {"completed": ["M1", "M2"], "scenarios": {"AT-10": "M1", "AT-02": "M2"}}

    assert at_report.missing_scenarios(map_, set()) == ["AT-02", "AT-10"]


@pytest.mark.parametrize(
    "map_",
    [
        {"scenarios": {"AT-01": "M1"}},
        {"completed": ["M1"]},
        {"completed": "M1", "scenarios": {"AT-01": "M1"}},
        {"completed": [1], "scenarios": {"AT-01": "M1"}},
        {"completed": ["M9"], "scenarios": {"AT-01": "M1"}},
        {"completed": ["M1"], "scenarios": ["AT-01"]},
        {"completed": ["M1"], "scenarios": {"AT-1": "M1"}},
        {"completed": ["M1"], "scenarios": {"AT-01": "M7"}},
        {"completed": ["M1"], "scenarios": {"AT-01": 1}},
    ],
    ids=[
        "no-completed",
        "no-scenarios",
        "completed-is-a-string",
        "completed-has-a-number",
        "unknown-completed-milestone",
        "scenarios-is-a-list",
        "malformed-scenario-id",
        "unknown-scenario-milestone",
        "milestone-is-a-number",
    ],
)
def test_missing_scenarios_rejects_a_malformed_map(map_):
    with pytest.raises(at_report.AcceptanceMapError):
        at_report.missing_scenarios(map_, set())


# --- unknown_tags ---


def test_unknown_tags_lists_tags_that_are_not_in_the_map():
    assert at_report.unknown_tags(SMALL_MAP, {"AT-01", "AT-99", "AT-7"}) == [
        "AT-7",
        "AT-99",
    ]


# --- the real map ---


def test_map_covers_all_52_scenarios():
    data = tomllib.loads(MAP_PATH.read_text(encoding="utf-8"))

    assert set(data["scenarios"]) == {f"AT-{n:02d}" for n in range(1, 53)}


def test_map_completed_milestones_are_known():
    data = tomllib.loads(MAP_PATH.read_text(encoding="utf-8"))

    assert data["completed"] == ["M0"]
    assert at_report.load_map(MAP_PATH) == data


def test_map_matches_delivery_appendix_b():
    """The map copies DELIVERY Appendix B exactly (drift fails here)."""
    text = DELIVERY.read_text(encoding="utf-8")
    appendix = text.split("## Appendix B.", 1)[1].split("## Appendix C.", 1)[0]
    expected: dict[str, str] = {}
    for row in re.finditer(r"^\| (M\d)[^|]*\|([^|]*)\|", appendix, re.MULTILINE):
        for scenario in re.findall(r"AT-\d{2}", row.group(2)):
            assert scenario not in expected
            expected[scenario] = row.group(1)

    actual = tomllib.loads(MAP_PATH.read_text(encoding="utf-8"))["scenarios"]

    assert len(expected) == 52
    assert actual == expected


# --- load_map ---


def test_load_map_reads_a_valid_file(tmp_path):
    path = _write_map(
        tmp_path / "map.toml",
        'completed = ["M1"]\n[scenarios]\nAT-01 = "M1"\nAT-05 = "M2"\n',
    )

    assert at_report.load_map(path) == {
        "completed": ["M1"],
        "scenarios": {"AT-01": "M1", "AT-05": "M2"},
    }


def test_load_map_rejects_a_missing_file(tmp_path):
    with pytest.raises(at_report.AcceptanceMapError, match=r"map\.toml"):
        at_report.load_map(tmp_path / "map.toml")


def test_load_map_rejects_invalid_toml(tmp_path):
    path = _write_map(tmp_path / "map.toml", 'completed = ["M1"\n')

    with pytest.raises(at_report.AcceptanceMapError, match="TOML"):
        at_report.load_map(path)


def test_load_map_rejects_an_empty_file(tmp_path):
    path = _write_map(tmp_path / "map.toml", "")

    with pytest.raises(at_report.AcceptanceMapError):
        at_report.load_map(path)


# --- tag collection ---


def test_parse_at_list_keeps_only_scenario_ids():
    output = (
        "AT-02\nAT-07\ntests/unit/test_x.py::test_a\n\nAT-02\n  AT-09\nno tests ran\n"
    )

    assert at_report.parse_at_list(output) == {"AT-02", "AT-07"}


def test_playwright_tags_come_from_spec_titles(tmp_path):
    e2e = tmp_path / "e2e"
    (e2e / "session").mkdir(parents=True)
    (e2e / "session" / "revoke.spec.ts").write_text(
        'test("a revoked session is signed out @AT-32", async () => {});\n'
        'test("also @AT-17 and @AT-28", async () => {});\n',
        encoding="utf-8",
    )
    (e2e / "notes.ts").write_text("// @AT-01 is not a spec file\n", encoding="utf-8")
    (e2e / "plain.spec.ts").write_text(
        'test("no tag here, mentions AT-02 only", async () => {});\n', encoding="utf-8"
    )

    assert at_report.playwright_tags(e2e) == {"AT-32", "AT-17", "AT-28"}


def test_playwright_tags_is_empty_when_there_is_no_e2e_folder(tmp_path):
    assert at_report.playwright_tags(tmp_path / "missing") == set()


def test_python_tags_runs_the_real_plugin_over_the_real_suite():
    """Collects the whole backend suite through tests.plugins.acceptance.

    M0 owns no AT scenario, so nothing may carry an AT tag yet.
    """
    tags = at_report.python_tags(REPO_ROOT / "backend")

    assert tags == set()


def _mini_backend(root: Path) -> Path:
    """A tiny backend: the real plugin in `tests/plugins` and a minimal pytest.ini."""
    plugins = root / "tests" / "plugins"
    plugins.mkdir(parents=True)
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (plugins / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy(REPO_ROOT / "backend" / "tests" / "plugins" / "acceptance.py", plugins)
    (root / "pytest.ini").write_text(
        "[pytest]\naddopts = --strict-markers\n", encoding="utf-8"
    )
    return root


def test_python_tags_returns_the_ids_that_tests_carry(tmp_path):
    backend = _mini_backend(tmp_path)
    (backend / "tests" / "test_a.py").write_text(
        "import pytest\n\n"
        '@pytest.mark.at("AT-07")\n'
        "def test_a():\n    pass\n\n"
        '@pytest.mark.at("AT-02")\n'
        '@pytest.mark.at("AT-31")\n'
        "def test_b():\n    pass\n\n"
        "def test_untagged():\n    pass\n",
        encoding="utf-8",
    )

    assert at_report.python_tags(backend) == {"AT-02", "AT-07", "AT-31"}


def test_python_tags_fails_closed_when_collection_fails(tmp_path):
    backend = _mini_backend(tmp_path)
    (backend / "tests" / "test_broken.py").write_text(
        "import not_a_module\n", encoding="utf-8"
    )

    with pytest.raises(at_report.TagCollectionError, match="exit status"):
        at_report.python_tags(backend)


def test_python_tags_fails_closed_when_a_mark_is_malformed(tmp_path):
    backend = _mini_backend(tmp_path)
    (backend / "tests" / "test_typo.py").write_text(
        'import pytest\n\n@pytest.mark.at("AT-7")\ndef test_typo():\n    pass\n',
        encoding="utf-8",
    )

    with pytest.raises(at_report.TagCollectionError, match="test_typo"):
        at_report.python_tags(backend)


# --- main ---


def test_main_passes_when_no_scenario_is_due(tmp_path, monkeypatch, capsys):
    map_path = _write_map(
        tmp_path / "map.toml", 'completed = ["M0"]\n[scenarios]\nAT-01 = "M1"\n'
    )
    _stub_tags(monkeypatch, set())

    status = at_report.main(["--map", str(map_path), "--e2e", str(tmp_path / "e2e")])

    assert status == 0
    assert "0 due" in capsys.readouterr().out


def test_main_passes_when_every_due_scenario_is_tagged(tmp_path, monkeypatch):
    map_path = _write_map(
        tmp_path / "map.toml",
        'completed = ["M1"]\n[scenarios]\nAT-01 = "M1"\nAT-02 = "M1"\n',
    )
    e2e = tmp_path / "e2e"
    e2e.mkdir()
    (e2e / "a.spec.ts").write_text('test("@AT-02", () => {});\n', encoding="utf-8")
    _stub_tags(monkeypatch, {"AT-01"})

    assert at_report.main(["--map", str(map_path), "--e2e", str(e2e)]) == 0


def test_main_fails_and_lists_a_missing_scenario(tmp_path, monkeypatch, capsys):
    map_path = _write_map(
        tmp_path / "map.toml",
        'completed = ["M1"]\n[scenarios]\nAT-01 = "M1"\nAT-02 = "M1"\nAT-05 = "M2"\n',
    )
    _stub_tags(monkeypatch, {"AT-01"})

    status = at_report.main(["--map", str(map_path), "--e2e", str(tmp_path / "e2e")])

    out = capsys.readouterr()
    assert status == 1
    assert "AT-02" in out.out
    assert "AT-05" not in out.out


def test_main_fails_on_a_tag_that_is_not_in_the_map(tmp_path, monkeypatch, capsys):
    map_path = _write_map(
        tmp_path / "map.toml", 'completed = ["M0"]\n[scenarios]\nAT-01 = "M1"\n'
    )
    _stub_tags(monkeypatch, {"AT-99"})

    status = at_report.main(["--map", str(map_path), "--e2e", str(tmp_path / "e2e")])

    assert status == 1
    assert "AT-99" in capsys.readouterr().out


def test_main_fails_when_the_map_is_missing(tmp_path, monkeypatch, capsys):
    _stub_tags(monkeypatch, set())

    status = at_report.main(["--map", str(tmp_path / "nope.toml")])

    assert status == 1
    assert "nope.toml" in capsys.readouterr().err


def test_main_fails_when_the_map_is_malformed(tmp_path, monkeypatch):
    map_path = _write_map(tmp_path / "map.toml", "completed = [\n")
    _stub_tags(monkeypatch, set())

    assert at_report.main(["--map", str(map_path)]) == 1


def test_main_fails_when_pytest_collection_fails(tmp_path, monkeypatch, capsys):
    map_path = _write_map(
        tmp_path / "map.toml", 'completed = ["M0"]\n[scenarios]\nAT-01 = "M1"\n'
    )

    def broken(_backend: Path) -> set[str]:
        raise at_report.TagCollectionError("pytest exit status 2")

    monkeypatch.setattr(at_report, "python_tags", broken)

    status = at_report.main(["--map", str(map_path), "--e2e", str(tmp_path / "e2e")])

    assert status == 1
    assert "exit status 2" in capsys.readouterr().err


def test_main_passes_on_the_real_map_and_suite():
    """M0 is the only completed milestone and owns no scenario, so the gate is green."""
    assert at_report.main([]) == 0
