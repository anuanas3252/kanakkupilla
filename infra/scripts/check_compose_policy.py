"""Check a resolved Compose config against the container policy (SR-30, CMP-03).

Usage:
    docker compose ... config --format json \\
        | python3 infra/scripts/check_compose_policy.py [--bind-address ADDRESS]

`make lint-infra` runs it on the production and the development config. The input is
the JSON that `docker compose config --format json` prints, so every variable is
already substituted and every override file is already merged. The rules:

1. Only caddy publishes ports. Every `host_ip` is 127.0.0.1 or the configured bind
   address, never empty or a wildcard. No service uses `network_mode`, which would
   bypass the Compose networks and the port bindings.
2. Every service has `no-new-privileges:true` and `cap_drop: [ALL]`, is not
   privileged, and adds only the capabilities in `ALLOWED_CAPS`.
3. Every service except caddy joins only internal networks.
4. The `app` and `data` networks exist and are internal.
5. No environment key that names a password, secret, token, or key holds a literal
   value. Secrets are files under /run/secrets (SR-10). A key that ends in `_FILE`
   holds the path of such a file, so it is allowed.
6. A `kanakku/` image (one that `make build` builds) has `pull_policy: never`. The
   `kanakku` namespace on Docker Hub is not ours, so Compose must never pull it, not
   even when the local tag is missing. Every other image is pinned by digest (SR-29).
7. Every service runs as a user that is not root, except the services in
   `ROOT_ENTRYPOINT_ALLOWED`.
8. postgres, api, and caddy have a health check that is not disabled.
9. Every service logs with `driver: json-file` and sets `max-size` (a whole number
   and a unit k, m or g, such as `10m`) and `max-file` (a whole number of 1 or more)
   in `logging.options`. Docker's default json-file driver never rotates its files, so
   without both options a container log grows until the disk is full. Driver `none`
   turns the logs off, and another driver is not rotated by these options.

Exit status: 0 when there is no violation, 1 when there are violations (one line
each, on stderr), and 2 when the input is not a resolved Compose config. Standard
library only.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from typing import Any

EDGE_SERVICE = "caddy"
LOOPBACK = "127.0.0.1"
# An empty host_ip, or no host_ip at all, binds every address, like the wildcards.
WILDCARD_ADDRESSES = frozenset({"", "0.0.0.0", "::"})  # noqa: S104 - the addresses to refuse
INTERNAL_NETWORKS = ("app", "data")
NO_NEW_PRIVILEGES = "no-new-privileges:true"

# postgres starts as root: infra/postgres/entrypoint.sh copies the secrets to a tmpfs
# and the image entrypoint prepares the data directory (CHOWN, DAC_OVERRIDE, FOWNER),
# then drops to the postgres user (SETGID, SETUID). No other service adds a capability.
ALLOWED_CAPS: dict[str, frozenset[str]] = {
    "postgres": frozenset({"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"}),
}
ROOT_ENTRYPOINT_ALLOWED = frozenset({"postgres"})
ROOT_USERS = frozenset({"root", "0"})
HEALTHCHECKED = ("postgres", "api", "caddy")
LOG_DRIVER = "json-file"
MAX_SIZE = re.compile(r"[1-9][0-9]*[kmg]", re.IGNORECASE)
MAX_FILE = re.compile(r"[0-9]+")

SECRET_NAME = re.compile(r"PASSWORD|SECRET|TOKEN|KEY", re.IGNORECASE)
FILE_SUFFIX = "_FILE"
OWN_IMAGE_PREFIX = "kanakku/"
NEVER_PULL = "never"
PINNED = re.compile(r"@sha256:[0-9a-f]{64}$")


def _cap_names(caps: Any) -> list[str]:
    """Normalise capability names: Docker accepts `chown`, `CHOWN` and `CAP_CHOWN`."""
    return [str(cap).upper().removeprefix("CAP_") for cap in caps or []]


def _ports(name: str, service: dict[str, Any], bind_address: str) -> list[str]:
    allowed = {LOOPBACK, bind_address} - WILDCARD_ADDRESSES
    problems: list[str] = []
    mode = service.get("network_mode")
    if mode is not None and mode != "none":
        problems.append(
            f"{name}: network_mode {mode} bypasses the Compose networks and ports"
        )
    ports = service.get("ports") or []
    if ports and name != EDGE_SERVICE:
        problems.append(f"{name}: publishes ports; only {EDGE_SERVICE} may")
    for port in ports:
        host_ip = port.get("host_ip", "")
        if host_ip not in allowed:
            where = host_ip or "every address"
            problems.append(
                f"{name}: port {port.get('published')}->{port.get('target')} binds "
                f"to {where}; bind it to {LOOPBACK} or the configured bind address"
            )
    return problems


def _privileges(name: str, service: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if NO_NEW_PRIVILEGES not in (service.get("security_opt") or []):
        problems.append(f"{name}: security_opt lacks {NO_NEW_PRIVILEGES}")
    if _cap_names(service.get("cap_drop")) != ["ALL"]:
        problems.append(f"{name}: cap_drop must be [ALL]")
    if service.get("privileged"):
        problems.append(f"{name}: runs privileged")
    extra = set(_cap_names(service.get("cap_add"))) - ALLOWED_CAPS.get(
        name, frozenset()
    )
    if extra:
        problems.append(f"{name}: cap_add has {', '.join(sorted(extra))}, not allowed")
    return problems


def _networks(
    name: str, service: dict[str, Any], networks: dict[str, Any]
) -> list[str]:
    if name == EDGE_SERVICE:
        return []
    return [
        f"{name}: joins network {network}, which is not internal; only "
        f"{EDGE_SERVICE} may"
        for network in service.get("networks") or {}
        if (networks.get(network) or {}).get("internal") is not True
    ]


def _environment(name: str, service: dict[str, Any]) -> list[str]:
    return [
        f"{name}: environment {key} holds a literal value; mount a secret file"
        for key, value in (service.get("environment") or {}).items()
        if value is not None
        and not key.upper().endswith(FILE_SUFFIX)
        and SECRET_NAME.search(key)
    ]


def _image(name: str, service: dict[str, Any]) -> list[str]:
    image = service.get("image") or ""
    if image.startswith(OWN_IMAGE_PREFIX):
        if service.get("pull_policy") == NEVER_PULL:
            return []
        return [
            f"{name}: image {image} needs pull_policy: {NEVER_PULL}; only make build "
            f"makes it, and a pull would fetch an image from a namespace we do not own"
        ]
    if PINNED.search(image):
        return []
    return [f"{name}: image {image or '(none)'} is not pinned with @sha256:<digest>"]


def _user(name: str, service: dict[str, Any]) -> list[str]:
    if name in ROOT_ENTRYPOINT_ALLOWED:
        return []
    user = str(service.get("user") or "")
    if not user:
        return [f"{name}: sets no user; run it as a non-root uid:gid"]
    if user.partition(":")[0] in ROOT_USERS:
        return [f"{name}: user {user} is root; run it as a non-root uid:gid"]
    return []


def _healthchecks(services: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for name in HEALTHCHECKED:
        service = services.get(name)
        if service is None:
            problems.append(f"{name}: missing; the stack needs it with a health check")
            continue
        check = service.get("healthcheck") or {}
        test = check.get("test") or ["NONE"]
        if check.get("disable") or test[0] == "NONE":
            problems.append(f"{name}: has no health check")
    return problems


def _logging(name: str, service: dict[str, Any]) -> list[str]:
    logging = service.get("logging")
    if not isinstance(logging, dict) or not logging:
        return [
            f"{name}: has no logging; set driver {LOG_DRIVER} with max-size and "
            f"max-file, so Docker rotates the container log"
        ]
    options = logging.get("options")
    if not isinstance(options, dict):
        options = {}
    problems: list[str] = []
    driver = logging.get("driver")
    if driver != LOG_DRIVER:
        problems.append(f"logging driver is {driver or '(unset)'}, not {LOG_DRIVER}")
    size = options.get("max-size")
    if size is None:
        problems.append("logging.options lacks max-size")
    elif not MAX_SIZE.fullmatch(str(size)):
        problems.append(f"logging.options max-size {size!r} is not a size such as 10m")
    count = options.get("max-file")
    if count is None:
        problems.append("logging.options lacks max-file")
    elif not (MAX_FILE.fullmatch(str(count)) and int(str(count)) >= 1):
        problems.append(
            f"logging.options max-file {count!r} is not a whole number of 1 or more"
        )
    return [f"{name}: {'; '.join(problems)}"] if problems else []


def check_policy(config: dict[str, Any], *, bind_address: str = LOOPBACK) -> list[str]:
    """Return one message per violation in a resolved Compose config."""
    services: dict[str, Any] = config.get("services") or {}
    networks: dict[str, Any] = config.get("networks") or {}
    violations: list[str] = []
    for name, service in services.items():
        violations += _ports(name, service, bind_address)
        violations += _privileges(name, service)
        violations += _networks(name, service, networks)
        violations += _environment(name, service)
        violations += _image(name, service)
        violations += _user(name, service)
        violations += _logging(name, service)
    for network in INTERNAL_NETWORKS:
        if network not in networks:
            violations.append(f"network {network}: missing; it must be internal")
        elif (networks[network] or {}).get("internal") is not True:
            violations.append(f"network {network}: must be internal")
    violations += _healthchecks(services)
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check `docker compose config --format json` (on stdin) "
        "against the container policy."
    )
    parser.add_argument(
        "--bind-address",
        default=LOOPBACK,
        help="the address caddy may publish on besides 127.0.0.1 "
        "(KANAKKU_BIND_ADDRESS)",
    )
    args = parser.parse_args(argv)

    try:
        config = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"check_compose_policy: the input is not JSON: {error}", file=sys.stderr)
        return 2
    if not isinstance(config, dict) or not isinstance(config.get("services"), dict):
        print(
            "check_compose_policy: the input is not a resolved Compose config "
            "(docker compose config --format json)",
            file=sys.stderr,
        )
        return 2

    project = config.get("name", "the config")
    violations = check_policy(config, bind_address=args.bind_address)
    for violation in violations:
        print(violation, file=sys.stderr)
    if violations:
        print(
            f"check_compose_policy: {len(violations)} violation(s) in {project}",
            file=sys.stderr,
        )
        return 1
    print(f"check_compose_policy: no violations in {project}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
