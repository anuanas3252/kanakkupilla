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
