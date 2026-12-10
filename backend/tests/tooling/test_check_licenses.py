"""Tests for infra/scripts/check_licenses.py (SR-29: no AGPL, no unknown licence).

The check must fail closed: an empty report, a report that is not JSON, or a
missing file is a failure, never a pass.
"""

import json
from pathlib import Path

import check_licenses
import pytest

PIP_OK = [
    {"Name": "fastapi", "Version": "0.166.0", "License": "MIT"},
    {
        "Name": "cryptography",
        "Version": "51.0.1",
        "License": "Apache-2.0 OR BSD-3-Clause",
    },
]
PNPM_OK = {
    "MIT": [{"name": "react", "versions": ["19.2.0"], "license": "MIT"}],
    "(MIT OR Apache-2.0)": [
        {"name": "dual", "versions": ["1.0.0"], "license": "(MIT OR Apache-2.0)"}
    ],
}


def _pip(entries) -> str:
    return json.dumps(entries)


def _pnpm(report) -> str:
    return json.dumps(report)


def test_clean_reports_pass():
    assert check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(PNPM_OK)) == []


@pytest.mark.parametrize(
    "licence",
    [
        "GNU Affero General Public License v3",
        "AGPL-3.0-or-later",
        "AGPL-3.0-only",
        "GNU Affero General Public License v3 or later (AGPLv3+)",
        "agpl-3.0",
        "MIT OR AGPL-3.0-only",
    ],
)
def test_agpl_python_package_is_reported(licence):
    entries = [*PIP_OK, {"Name": "pymupdf", "Version": "1.0", "License": licence}]

    found = check_licenses.find_licence_problems(_pip(entries), _pnpm(PNPM_OK))

    assert len(found) == 1
    assert "pymupdf" in found[0]


def test_agpl_npm_package_is_reported():
    report = {
        **PNPM_OK,
        "AGPL-3.0-only": [
            {"name": "bad-widget", "versions": ["2.0.0"], "license": "AGPL-3.0-only"}
        ],
    }

    found = check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(report))

    assert len(found) == 1
    assert "bad-widget" in found[0]


def test_npm_licence_comes_from_the_group_key_when_the_entry_has_none():
    report = {
        **PNPM_OK,
        "AGPL-3.0-or-later": [{"name": "bare-entry", "versions": ["1.0.0"]}],
    }

    found = check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(report))

    assert found and "bare-entry" in found[0]


def test_lgpl_and_gpl_are_not_agpl():
    entries = [
        {
            "Name": "psycopg",
            "Version": "3",
            "License": "GNU Lesser General Public License v3 (LGPLv3)",
        },
        {"Name": "gpl-thing", "Version": "1", "License": "GPL-3.0-only"},
    ]

    assert check_licenses.find_licence_problems(_pip(entries), _pnpm(PNPM_OK)) == []


@pytest.mark.parametrize("empty", ["", "   ", "[]", "{}", "null"])
def test_empty_python_report_fails(empty):
    with pytest.raises(check_licenses.LicenceReportError, match="pip-licenses"):
        check_licenses.find_licence_problems(empty, _pnpm(PNPM_OK))


@pytest.mark.parametrize("empty", ["", "   ", "[]", "{}", "null"])
def test_empty_npm_report_fails(empty):
    with pytest.raises(check_licenses.LicenceReportError, match="pnpm"):
        check_licenses.find_licence_problems(_pip(PIP_OK), empty)


@pytest.mark.parametrize("garbage", ["not json", "{", "<html>502</html>"])
def test_unparseable_report_fails(garbage):
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(garbage, _pnpm(PNPM_OK))
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(_pip(PIP_OK), garbage)


def test_report_of_the_wrong_shape_fails():
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(_pip({"Name": "x"}), _pnpm(PNPM_OK))
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(_pip(["just a string"]), _pnpm(PNPM_OK))
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(["list"]))
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm({"MIT": "not a list"}))


@pytest.mark.parametrize(
    "licence",
    ["UNKNOWN", "unknown", "  Unknown  ", "", "   ", "MIT; UNKNOWN"],
    ids=["upper", "lower", "padded", "empty", "blank", "mixed-with-unknown"],
)
def test_python_package_with_an_unknown_licence_is_reported(licence):
    """A package without licence metadata could be AGPL, so it cannot pass."""
    entries = [*PIP_OK, {"Name": "mystery", "Version": "1.0", "License": licence}]

    found = check_licenses.find_licence_problems(_pip(entries), _pnpm(PNPM_OK))

    assert len(found) == 1
    assert "mystery" in found[0]
    assert "unknown" in found[0]


@pytest.mark.parametrize(
    "entry",
    [{"Name": "mystery", "Version": "1.0"}, {"Name": "mystery", "License": None}],
    ids=["missing-key", "null"],
)
def test_python_package_without_a_licence_field_is_reported(entry):
    found = check_licenses.find_licence_problems(_pip([*PIP_OK, entry]), _pnpm(PNPM_OK))

    assert len(found) == 1
    assert "mystery" in found[0]
    assert "unknown" in found[0]


@pytest.mark.parametrize("group", ["Unknown", "UNKNOWN", "unknown", " Unknown ", ""])
def test_npm_package_in_an_unknown_licence_group_is_reported(group):
    report = {
        **PNPM_OK,
        group: [{"name": "mystery-widget", "versions": ["2.0.0"]}],
    }

    found = check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(report))

    assert len(found) == 1
    assert "mystery-widget" in found[0]
    assert "unknown" in found[0]


@pytest.mark.parametrize("licence", ["Unknown", "", None])
def test_npm_package_with_an_unknown_licence_field_is_reported(licence):
    """The group can say MIT while the entry itself says Unknown, or nothing."""
    entry = {"name": "mystery-widget", "versions": ["2.0.0"], "license": licence}
    report = {**PNPM_OK, "MIT": [*PNPM_OK["MIT"], entry]}

    found = check_licenses.find_licence_problems(_pip(PIP_OK), _pnpm(report))

    if licence is None:
        assert found == []  # the group key MIT is the licence
    else:
        assert len(found) == 1
        assert "mystery-widget" in found[0]


def test_known_permissive_and_copyleft_licences_still_pass():
    """Control: unknown-licence checks must not flag licences that are known."""
    entries = [
        {"Name": "a", "Version": "1", "License": "MIT"},
        {"Name": "b", "Version": "1", "License": "MIT; MIT License"},
        {"Name": "c", "Version": "1", "License": "LGPL-3.0-only"},
        {"Name": "d", "Version": "1", "License": "GPL-3.0-only"},
        {"Name": "e", "Version": "1", "License": "Apache Software License"},
    ]
    report = {
        "MIT": [{"name": "x", "versions": ["1"], "license": "MIT"}],
        "ISC": [{"name": "y", "versions": ["1"], "license": "ISC"}],
        "0BSD": [{"name": "z", "versions": ["1"], "license": "0BSD"}],
    }

    assert check_licenses.find_licence_problems(_pip(entries), _pnpm(report)) == []


def test_python_entry_without_a_name_fails():
    with pytest.raises(check_licenses.LicenceReportError):
        check_licenses.find_licence_problems(
            _pip([{"Version": "1", "License": "MIT"}]), _pnpm(PNPM_OK)
        )


def _write(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


def test_main_exits_zero_for_clean_reports(tmp_path, capsys):
    pip = _write(tmp_path, "pip.json", _pip(PIP_OK))
    pnpm = _write(tmp_path, "pnpm.json", _pnpm(PNPM_OK))

    assert check_licenses.main(["--pip", str(pip), "--pnpm", str(pnpm)]) == 0
    assert "AGPL" not in capsys.readouterr().err


def test_main_exits_one_on_agpl(tmp_path, capsys):
    pip = _write(
        tmp_path,
        "pip.json",
        _pip([*PIP_OK, {"Name": "pymupdf", "Version": "1", "License": "AGPL-3.0"}]),
    )
    pnpm = _write(tmp_path, "pnpm.json", _pnpm(PNPM_OK))

    assert check_licenses.main(["--pip", str(pip), "--pnpm", str(pnpm)]) == 1
    assert "pymupdf" in capsys.readouterr().err


def test_main_exits_one_on_an_unknown_licence(tmp_path, capsys):
    pip = _write(
        tmp_path,
        "pip.json",
        _pip([*PIP_OK, {"Name": "mystery", "Version": "1", "License": "UNKNOWN"}]),
    )
    pnpm = _write(tmp_path, "pnpm.json", _pnpm(PNPM_OK))

    assert check_licenses.main(["--pip", str(pip), "--pnpm", str(pnpm)]) == 1
    assert "mystery" in capsys.readouterr().err


def test_main_exits_one_on_an_empty_report(tmp_path, capsys):
    pip = _write(tmp_path, "pip.json", "")
    pnpm = _write(tmp_path, "pnpm.json", _pnpm(PNPM_OK))

    assert check_licenses.main(["--pip", str(pip), "--pnpm", str(pnpm)]) == 1
    assert "pip-licenses" in capsys.readouterr().err


def test_main_exits_one_when_a_report_file_is_missing(tmp_path, capsys):
    pnpm = _write(tmp_path, "pnpm.json", _pnpm(PNPM_OK))

    assert (
        check_licenses.main(
            ["--pip", str(tmp_path / "missing.json"), "--pnpm", str(pnpm)]
        )
        == 1
    )
    assert "missing.json" in capsys.readouterr().err
