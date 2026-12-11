"""Tests for infra/scripts/check_secret_access.py (ruling T30, from the T8 review).

On a native Docker Engine a file secret keeps its host owner and mode inside the
container, so a container user reads it only if the permission bits allow it. Docker
Desktop hides that. The check applies the native rules on the host, to the real files,
so these tests use real files under tmp_path, owned by whoever runs the tests.
"""

import io
import json
import os
from pathlib import Path
from typing import Any

import check_secret_access as access
import pytest

GID = os.getgid()
UID = os.getuid()
# A uid and a gid that are neither the test runner's nor root's.
APP_UID = 10001 if UID != 10001 else 10003
APP_GID = 10001 if GID != 10001 else 10003


def _secret(tmp_path: Path, name: str, mode: int) -> Path:
    # The directory of a secret is mode 0700 (setup_secrets.py), whatever the umask.
    tmp_path.chmod(0o700)
    path = tmp_path / name
    path.write_text("not-a-real-value", encoding="ascii")
    path.chmod(mode)
    return path


def _config(path: Path, **service: Any) -> dict[str, Any]:
    service.setdefault("secrets", [{"source": "db", "target": "kanakku_db_password"}])
    return {
        "name": "kanakku-prod",
        "secrets": {"db": {"name": "kanakku-prod_db", "file": str(path)}},
        "services": {"api": service},
    }


def _app(path: Path, **extra: Any) -> dict[str, Any]:
    return _config(path, **({"user": f"{APP_UID}:{APP_GID}"} | extra))


def test_group_readable_secret_is_readable_through_group_add(tmp_path):
    path = _secret(tmp_path, "db", 0o640)

    assert access.check_secret_access(_app(path, group_add=[str(GID)])) == []


def test_secret_is_unreadable_without_the_group(tmp_path):
    path = _secret(tmp_path, "db", 0o640)

    violations = access.check_secret_access(_app(path))

    assert len(violations) == 1
    assert violations[0].startswith("api: cannot read secret db")
    assert f"KANAKKU_SECRETS_GID to {GID}" in violations[0]


def test_owner_only_secret_is_unreadable_even_with_the_group(tmp_path):
    """The mode 0600 of the first setup_secrets.py: the T8 finding."""
    path = _secret(tmp_path, "db", 0o600)

    violations = access.check_secret_access(_app(path, group_add=[str(GID)]))

    assert len(violations) == 1
    assert "mode 0600" in violations[0]
    assert "setup-secrets" in violations[0]


def test_wrong_group_is_reported(tmp_path):
    path = _secret(tmp_path, "db", 0o640)

    violations = access.check_secret_access(_app(path, group_add=[str(APP_GID + 1)]))

    assert f"KANAKKU_SECRETS_GID to {GID}" in violations[0]


def test_owner_reads_by_the_owner_bits(tmp_path):
    readable = _secret(tmp_path, "db", 0o600)
    assert access.check_secret_access(_config(readable, user=f"{UID}:{GID}")) == []

    # The owner class decides for the owner, even when the group could read.
    unreadable = _secret(tmp_path, "db2", 0o040)
    violations = access.check_secret_access(
        _config(unreadable, user=f"{UID}:{GID}", group_add=[str(GID)])
    )
    assert len(violations) == 1


def test_root_with_dac_override_reads_any_secret(tmp_path):
    """postgres: its entrypoint copies the secrets as root, then drops to postgres."""
    path = _secret(tmp_path, "db", 0o600)

    assert access.check_secret_access(_config(path, cap_add=["DAC_OVERRIDE"])) == []


def test_root_without_dac_override_cannot_read_another_users_secret(tmp_path):
    if UID == 0:
        pytest.skip("the secret would belong to root")
    path = _secret(tmp_path, "db", 0o600)

    violations = access.check_secret_access(_config(path, cap_drop=["ALL"]))

    assert len(violations) == 1


def test_missing_secret_file_is_reported(tmp_path):
    violations = access.check_secret_access(
        _app(tmp_path / "absent", group_add=[str(GID)])
    )

    assert violations == [
        f"api: secret db: {tmp_path / 'absent'} is missing; run make setup-secrets"
    ]


@pytest.mark.parametrize(
    "extra", [{"user": "kanakku"}, {"user": "10001"}, {"group_add": ["secrets"]}]
)
def test_identity_must_be_numeric(tmp_path, extra):
    path = _secret(tmp_path, "db", 0o640)
    config = _app(path, **({"group_add": [str(GID)]} | extra))

    violations = access.check_secret_access(config)

    assert len(violations) == 1
    assert "numeric" in violations[0]


# --- SR-10: the files and the directory stay closed to every other host user ---


def _mode_id(mode: int) -> str:
    return f"{mode:04o}"


@pytest.mark.parametrize("mode", [0o644, 0o641, 0o642, 0o647], ids=_mode_id)
def test_secret_with_others_bits_is_rejected(tmp_path, mode):
    """A file copied under umask 022 is 0644: every local user reads the password."""
    path = _secret(tmp_path, "db", mode)

    violations = access.check_secret_access(_app(path, group_add=[str(GID)]))

    assert len(violations) == 1
    assert violations[0].startswith("secret db: ")
    assert f"has mode {mode:04o}" in violations[0]
    assert "other host users" in violations[0]
    assert "setup-secrets" in violations[0]


@pytest.mark.parametrize("mode", [0o750, 0o710, 0o701, 0o755], ids=_mode_id)
def test_secrets_directory_with_group_or_others_bits_is_rejected(tmp_path, mode):
    directory = tmp_path / "prod"
    directory.mkdir()
    path = _secret(directory, "db", 0o640)
    directory.chmod(mode)

    violations = access.check_secret_access(_app(path, group_add=[str(GID)]))

    assert len(violations) == 1
    assert violations[0].startswith("secret db: ")
    assert f"directory {directory} has mode {mode:04o}" in violations[0]
    assert "setup-secrets" in violations[0]


def _stat_with_root_group(monkeypatch, path: Path) -> None:
    """Make `os.stat(path)` report gid 0. Other paths keep their real stat.

    `sudo make setup-secrets` leaves gid 0 on the files. The test runner is not root,
    so it cannot chgrp a real file to 0.
    """
    real_stat = os.stat

    def stat(target: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        info = real_stat(target, *args, **kwargs)
        if str(target) != str(path):
            return info
        fields = tuple(info)
        return os.stat_result((*fields[:5], 0, *fields[6:10]))

    monkeypatch.setattr(os, "stat", stat)


def test_secret_in_the_root_group_is_rejected(tmp_path, monkeypatch):
    path = _secret(tmp_path, "db", 0o640)
    _stat_with_root_group(monkeypatch, path)

    # A root service reads the file whatever its group (DAC_OVERRIDE), so only the
    # file is wrong.
    violations = access.check_secret_access(_config(path, cap_add=["DAC_OVERRIDE"]))

    assert len(violations) == 1
    assert violations[0].startswith("secret db: ")
    assert "has gid 0" in violations[0]
    assert "KANAKKU_SECRETS_GID" in violations[0]


def test_sudo_setup_secrets_is_reported_for_the_file_and_for_the_service(
    tmp_path, monkeypatch
):
    """The file has gid 0, so KANAKKU_SECRETS_GID is 0 and api joins the root group."""
    path = _secret(tmp_path, "db", 0o640)
    _stat_with_root_group(monkeypatch, path)

    violations = access.check_secret_access(_app(path, group_add=["0"]))

    assert len(violations) == 2
    assert any(v.startswith("secret db: ") and "has gid 0" in v for v in violations)
    assert any(v.startswith("api: runs in the root group") for v in violations)


@pytest.mark.parametrize(
    "extra",
    [
        {"user": f"{APP_UID}:0", "group_add": [str(GID)]},
        {"group_add": [str(GID), "0"]},
    ],
    ids=["user-gid-0", "group-add-0"],
)
def test_non_root_service_in_the_root_group_is_rejected(tmp_path, extra):
    path = _secret(tmp_path, "db", 0o640)

    violations = access.check_secret_access(_app(path, **extra))

    assert len(violations) == 1
    assert violations[0].startswith("api: runs in the root group")
    assert "gid 0" in violations[0]


def test_root_service_is_not_reported_for_the_root_group(tmp_path):
    """postgres runs as root by design, so its own gid 0 is no finding."""
    path = _secret(tmp_path, "db", 0o640)

    assert access.check_secret_access(_config(path, cap_add=["DAC_OVERRIDE"])) == []


def test_a_shared_secret_with_a_wrong_mode_is_reported_once(tmp_path):
    path = _secret(tmp_path, "db", 0o644)
    config = _app(path, group_add=[str(GID)])
    config["services"]["migrate"] = dict(config["services"]["api"])

    violations = access.check_secret_access(config)

    assert len(violations) == 1
    assert violations[0].startswith("secret db: ")


def test_services_without_secrets_are_ignored(tmp_path):
    config = _config(_secret(tmp_path, "db", 0o600), secrets=[], user="node")

    assert access.check_secret_access(config) == []


def test_undefined_secret_is_reported(tmp_path):
    config = _app(_secret(tmp_path, "db", 0o640), group_add=[str(GID)])
    config["services"]["api"]["secrets"].append({"source": "nope"})

    assert access.check_secret_access(config) == ["api: secret nope is not defined"]


def test_main_passes_and_fails(tmp_path, monkeypatch, capsys):
    path = _secret(tmp_path, "db", 0o640)
    ok = _app(path, group_add=[str(GID)])
    bad = _app(path)

    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(ok)))
    assert access.main([]) == 0
    assert "every service can read its secrets" in capsys.readouterr().out

    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(bad)))
    assert access.main([]) == 1
    assert "api: cannot read secret db" in capsys.readouterr().err


def test_main_fails_closed_on_input_that_is_not_a_config(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))

    assert access.main([]) == 2
