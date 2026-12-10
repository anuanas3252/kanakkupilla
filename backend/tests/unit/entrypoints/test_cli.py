"""The admin CLI's argument handling (Task 16). These tests need no database.

A bad command line exits 2 before the CLI reads any setting, so every test here makes
`load_settings` fail the test if it is called. The commands themselves are covered by
`tests/integration/cli`.
"""

from typing import NoReturn

import pytest

from kanakku.entrypoints import cli


@pytest.fixture(autouse=True)
def no_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> NoReturn:
        pytest.fail("the CLI read its settings before it checked the command line")

    monkeypatch.setattr(cli, "load_settings", refuse)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["unknown"],
        ["create-owner"],
        ["create-owner", "--login", "owner", "--output", "xml"],
        ["create-owner", "--login", "owner", "--password", "hunter2hunter2"],
        ["revoke-sessions", "--all"],
        ["maintenance"],
        ["maintenance", "maybe"],
        ["maintenance", "off", "--reason", "not allowed"],
        ["maintenance", "on", "--reason"],
    ],
)
def test_a_bad_command_line_exits_2(argv, capsys):
    assert cli.main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "usage:" in captured.err


def test_help_exits_0(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    for command in ("create-owner", "revoke-sessions", "maintenance"):
        assert command in out


def test_the_exit_codes_are_the_documented_ones():
    assert (
        cli.EXIT_OK,
        cli.EXIT_FAILURE,
        cli.EXIT_USAGE,
        cli.EXIT_OWNER_EXISTS,
        cli.EXIT_INVALID,
    ) == (0, 1, 2, 3, 4)
