"""Check that every service can read its secret files on a native Docker Engine.

Usage:
    docker compose ... config --format json \\
        | python3 infra/scripts/check_secret_access.py

`make up` and `make dev` run it before they start a stack. Compose mounts a file
secret into the container as it is on the host, with the same owner, group and mode
(it ignores the `uid`, `gid` and `mode` settings of a file secret). On a native Docker
Engine (a Linux host, CI) a container user can then read the file only if the normal
permission bits let it. Docker Desktop hides this: its file sharing shows every file
as owned by whoever reads it, so a container that works there can fail on a native
engine. This check applies the native rules on the host, to the real files, so it
gives the same answer on both:

- A service with no `user` runs as root. With CAP_DAC_OVERRIDE it reads any file.
  That is postgres: its entrypoint (infra/postgres/entrypoint.sh) copies the secrets
  as root into a tmpfs that the postgres user owns.
- Any other service reads a file when its uid owns the file and the owner may read,
  or else one of its groups (the gid of `user`, and `group_add`) is the group of the
  file and the group may read, or else others may read.

setup_secrets.py writes mode 0640, so the way in is the group: api and migrate join
the group of the files with `group_add: [${KANAKKU_SECRETS_GID}]`.

Exit status: 0 when every service can read its secrets, 1 when one cannot (or a file
is missing), 2 when the input is not a resolved Compose config. Standard library only.
"""

import argparse
import json
import os
import stat
import sys
from collections.abc import Sequence
from typing import Any

ROOT = 0
OVERRIDE_CAPS = frozenset({"DAC_OVERRIDE", "DAC_READ_SEARCH"})


class IdentityError(ValueError):
    """The service names its user or a group in a form this check cannot resolve."""


def _number(value: str, what: str) -> int:
    if not value.isdigit():
        message = f"{what} {value} is not numeric; use numeric ids"
        raise IdentityError(message)
    return int(value)


def _identity(service: dict[str, Any]) -> tuple[int, frozenset[int]]:
    """Return the uid and the groups that the service process runs with."""
    user = str(service.get("user") or "")
    if not user:
        groups = {ROOT}
        uid = ROOT
    else:
        uid_text, has_gid, gid_text = user.partition(":")
        if not has_gid:
            message = f"user {user} has no gid; use a numeric uid:gid"
            raise IdentityError(message)
        uid = _number(uid_text, "user")
        groups = {_number(gid_text, "user gid")}
    groups |= {_number(str(gid), "group_add") for gid in service.get("group_add") or []}
    return uid, frozenset(groups)


def _can_read(uid: int, groups: frozenset[int], info: os.stat_result) -> bool:
    """POSIX permission bits: the first class that matches decides."""
    if uid == info.st_uid:
        return bool(info.st_mode & stat.S_IRUSR)
    if info.st_gid in groups:
        return bool(info.st_mode & stat.S_IRGRP)
    return bool(info.st_mode & stat.S_IROTH)


def _overrides(service: dict[str, Any], uid: int) -> bool:
    """Whether root reads past the permission bits (Docker accepts `CAP_` names)."""
    added = service.get("cap_add") or []
    caps = {str(cap).upper().removeprefix("CAP_") for cap in added}
    return uid == ROOT and bool(caps & OVERRIDE_CAPS)


def _service(
    name: str, service: dict[str, Any], definitions: dict[str, Any]
) -> list[str]:
    secrets = service.get("secrets") or []
    if not secrets:
        return []
    try:
        uid, groups = _identity(service)
    except IdentityError as error:
        return [f"{name}: {error}"]
    problems: list[str] = []
    for secret in secrets:
        source = secret.get("source")
        path = (definitions.get(source) or {}).get("file")
        if path is None:
            problems.append(f"{name}: secret {source} is not defined")
            continue
        try:
            info = os.stat(path)
        except FileNotFoundError:
            problems.append(
                f"{name}: secret {source}: {path} is missing; run make setup-secrets"
            )
            continue
        if _overrides(service, uid) or _can_read(uid, groups, info):
            continue
        mode = stat.S_IMODE(info.st_mode)
        problems.append(
            f"{name}: cannot read secret {source} on a native Docker Engine: {path} "
            f"has uid {info.st_uid}, gid {info.st_gid}, mode {mode:04o}, and the "
            f"service runs as uid {uid} with groups {sorted(groups)}. Run make "
            f"setup-secrets (it sets mode 0640) and set KANAKKU_SECRETS_GID to "
            f"{info.st_gid} in the env file"
        )
    return problems


def check_secret_access(config: dict[str, Any]) -> list[str]:
    """Return one message per secret that a service could not read."""
    definitions: dict[str, Any] = config.get("secrets") or {}
    problems: list[str] = []
    for name, service in (config.get("services") or {}).items():
        problems += _service(name, service, definitions)
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that every service in `docker compose config --format "
        "json` (on stdin) can read its secret files on a native Docker Engine."
    )
    parser.parse_args(argv)

    try:
        config = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"check_secret_access: the input is not JSON: {error}", file=sys.stderr)
        return 2
    if not isinstance(config, dict) or not isinstance(config.get("services"), dict):
        print(
            "check_secret_access: the input is not a resolved Compose config "
            "(docker compose config --format json)",
            file=sys.stderr,
        )
        return 2

    project = config.get("name", "the config")
    problems = check_secret_access(config)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"check_secret_access: every service can read its secrets in {project}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
