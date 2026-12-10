"""Tests for infra/scripts/setup_secrets.py, run in-process via main() (ruling T8).

The files are mode 0640, not 0600 (ruling T30): on a native Docker Engine a file
secret keeps its host owner and mode inside the container, and the api and migrate
containers read it through the group (compose `group_add`). The directory stays 0700.
"""

import base64
import errno
import os
import re
import stat
from pathlib import Path

import pytest
import setup_secrets

from kanakku.platform.security.crypto import parse_key_ring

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


def test_creates_all_files_with_mode_0640(tmp_path):
    assert _run(tmp_path) == 0

    env_dir = tmp_path / "test"
    assert _mode(env_dir) == 0o700
    assert {path.name for path in env_dir.iterdir()} == EXPECTED_FILES
    for path in env_dir.iterdir():
        assert _mode(path) == 0o640, path.name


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
    assert _mode(env_dir / "pg_kanakku_api_password") == 0o640


def test_existing_directory_is_tightened_to_0700(tmp_path):
    env_dir = tmp_path / "test"
    env_dir.mkdir(mode=0o755)
    env_dir.chmod(0o755)

    _run(tmp_path)

    assert _mode(env_dir) == 0o700


@pytest.mark.parametrize("old_mode", [0o600, 0o644, 0o400])
def test_second_run_sets_the_mode_of_existing_files(tmp_path, capsys, old_mode):
    """Secrets made by an earlier version keep their value and get mode 0640."""
    _run(tmp_path)
    env_dir = tmp_path / "test"
    for path in env_dir.iterdir():
        path.chmod(old_mode)
    before = _contents(env_dir)
    capsys.readouterr()

    assert _run(tmp_path) == 0

    assert _contents(env_dir) == before
    assert {path.name: _mode(path) for path in env_dir.iterdir()} == dict.fromkeys(
        EXPECTED_FILES, 0o640
    )
    assert capsys.readouterr().out == ""


def test_refuses_a_symlinked_environment_directory(tmp_path, capsys):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o755)
    elsewhere.chmod(0o755)
    root = tmp_path / "secrets"
    root.mkdir()
    (root / "test").symlink_to(elsewhere, target_is_directory=True)

    assert _run(root) == 1

    assert "symbolic link" in capsys.readouterr().err
    assert list(elsewhere.iterdir()) == []
    assert _mode(elsewhere) == 0o755


def test_refuses_a_symlinked_secret_file(tmp_path, capsys):
    env_dir = tmp_path / "test"
    env_dir.mkdir()
    target = tmp_path / "target"
    target.write_text("x", encoding="ascii")
    target.chmod(0o600)
    (env_dir / "app_encryption_key").symlink_to(target)

    assert _run(tmp_path) == 1

    assert "app_encryption_key" in capsys.readouterr().err
    assert _mode(target) == 0o600


def test_failed_write_closes_the_file_and_removes_it(tmp_path, monkeypatch):
    opened: list[int] = []
    real_open = os.open

    def recording_open(*args, **kwargs):
        fd = real_open(*args, **kwargs)
        opened.append(fd)
        return fd

    def failing_fchmod(fd, mode):
        raise OSError(errno.EPERM, "fchmod refused")

    # setup_secrets calls os.open and os.fchmod through the os module.
    monkeypatch.setattr(os, "open", recording_open)
    monkeypatch.setattr(os, "fchmod", failing_fchmod)

    with pytest.raises(OSError, match="fchmod refused"):
        _run(tmp_path)

    assert len(opened) == 1
    with pytest.raises(OSError) as closed:
        os.fstat(opened[0])
    assert closed.value.errno == errno.EBADF
    assert list((tmp_path / "test").iterdir()) == []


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
    _run(tmp_path)

    text = (tmp_path / "test" / "app_encryption_key").read_text(encoding="ascii")
    keys, current_version = parse_key_ring(text)

    assert current_version == 1
    assert set(keys) == {1}
    assert len(keys[1]) == 32
