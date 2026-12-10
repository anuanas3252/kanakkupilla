"""Tests for infra/scripts/setup_secrets.py, run in-process via main() (ruling T8)."""

import base64
import re
import stat
from pathlib import Path

import pytest
import setup_secrets

ROLES = ("migrator", "api", "ai", "indexer", "worker", "dispatcher", "backup")
PASSWORD_FILES = frozenset(
    {"pg_superuser_password", *(f"pg_kanakku_{role}_password" for role in ROLES)}
)
EXPECTED_FILES = PASSWORD_FILES | {"app_encryption_key"}
# secrets.token_urlsafe(32): 32 random bytes as unpadded base64url, with no newline.
PASSWORD = re.compile(r"[A-Za-z0-9_-]{43}")
KEY_LINE = re.compile(r"1:(?P<key>[A-Za-z0-9+/]{43}=)")


def _run(root: Path, env: str = "test") -> int:
    return setup_secrets.main(["--env", env, "--root", str(root)])


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _contents(directory: Path) -> dict[str, str]:
    return {path.name: path.read_text(encoding="ascii") for path in directory.iterdir()}


def test_creates_all_files_with_mode_0600(tmp_path):
    assert _run(tmp_path) == 0

    env_dir = tmp_path / "test"
    assert _mode(env_dir) == 0o700
    assert {path.name for path in env_dir.iterdir()} == EXPECTED_FILES
    for path in env_dir.iterdir():
        assert _mode(path) == 0o600, path.name


def test_prints_only_the_names_it_created(tmp_path, capsys):
    _run(tmp_path)

    lines = capsys.readouterr().out.splitlines()
    assert sorted(lines) == sorted(EXPECTED_FILES)


def test_passwords_are_distinct_url_safe_tokens(tmp_path):
    _run(tmp_path)

    contents = _contents(tmp_path / "test")
    passwords = [contents[name] for name in PASSWORD_FILES]
    for name in PASSWORD_FILES:
        assert PASSWORD.fullmatch(contents[name]), name
    assert len(set(passwords)) == len(passwords)


def test_second_run_does_not_overwrite(tmp_path, capsys):
    _run(tmp_path)
    before = _contents(tmp_path / "test")
    capsys.readouterr()

    assert _run(tmp_path) == 0

    assert _contents(tmp_path / "test") == before
    assert capsys.readouterr().out == ""


def test_second_run_creates_only_missing_files(tmp_path, capsys):
    _run(tmp_path)
    env_dir = tmp_path / "test"
    (env_dir / "pg_kanakku_api_password").unlink()
    before = _contents(env_dir)
    capsys.readouterr()

    _run(tmp_path)

    after = _contents(env_dir)
    assert capsys.readouterr().out.splitlines() == ["pg_kanakku_api_password"]
    assert {name: after[name] for name in before} == before
    assert PASSWORD.fullmatch(after["pg_kanakku_api_password"])
    assert _mode(env_dir / "pg_kanakku_api_password") == 0o600


def test_existing_directory_is_tightened_to_0700(tmp_path):
    env_dir = tmp_path / "test"
    env_dir.mkdir(mode=0o755)
    env_dir.chmod(0o755)

    _run(tmp_path)

    assert _mode(env_dir) == 0o700


def test_environments_get_separate_directories(tmp_path):
    _run(tmp_path, env="dev")
    _run(tmp_path, env="prod")

    assert {path.name for path in tmp_path.iterdir()} == {"dev", "prod"}
    assert _contents(tmp_path / "dev") != _contents(tmp_path / "prod")


def test_rejects_unknown_environment(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        _run(tmp_path, env="staging")

    assert exit_info.value.code == 2
    assert list(tmp_path.iterdir()) == []


def test_key_file_holds_one_version_1_key_of_32_bytes(tmp_path):
    _run(tmp_path)

    text = (tmp_path / "test" / "app_encryption_key").read_text(encoding="ascii")
    match = KEY_LINE.fullmatch(text)
    assert match is not None
    assert len(base64.b64decode(match["key"], validate=True)) == 32


def test_key_file_parses_as_key_ring(tmp_path):
    # Task 7 owns parse_key_ring. Until its branch merges, this test skips.
    crypto = pytest.importorskip(
        "kanakku.platform.security.crypto", reason="parse_key_ring arrives with Task 7"
    )
    _run(tmp_path)

    text = (tmp_path / "test" / "app_encryption_key").read_text(encoding="ascii")
    keys, current_version = crypto.parse_key_ring(text)

    assert current_version == 1
    assert set(keys) == {1}
    assert len(keys[1]) == 32
