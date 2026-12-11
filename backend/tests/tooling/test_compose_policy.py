"""Tests for infra/scripts/check_compose_policy.py (SR-30, ARCHITECTURE 11.7).

`check_policy` reads the JSON that `docker compose config --format json` prints. The
fixture below has the shape of that output for the production stack. Each test
breaks one rule of a valid config and expects a violation that names the service.
`make lint-infra` runs the same check on the real resolved configs.
"""

import io
import json
from typing import Any

import check_compose_policy as policy
import pytest

DIGEST = "sha256:" + "0123456789abcdef" * 4
POSTGRES_CAPS = ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"]


def _hardened(**service: Any) -> dict[str, Any]:
    return {
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        **service,
    }


def _rotated_logs() -> dict[str, Any]:
    """The logging block of every service: json-file with rotation. A fresh copy."""
    return {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}


def _port(published: str, target: int, host_ip: str | None) -> dict[str, Any]:
    port: dict[str, Any] = {
        "mode": "ingress",
        "target": target,
        "published": published,
        "protocol": "tcp",
    }
    if host_ip is not None:
        port["host_ip"] = host_ip
    return port


def valid_config() -> dict[str, Any]:
    """A production config that passes every rule. A fresh copy on every call."""
    app_env = {
        "KANAKKU_ENVIRONMENT": "prod",
        "KANAKKU_PUBLIC_ORIGIN": "https://kanakku.localhost",
        "KANAKKU_DB_HOST": "postgres",
        "KANAKKU_SESSION_IDLE_MINUTES": "30",
        "KANAKKU_SESSION_ABSOLUTE_HOURS": "12",
    }
    return {
        "name": "kanakku-prod",
        "networks": {
            "edge": {"name": "kanakku-prod_edge", "ipam": {}},
            "app": {"name": "kanakku-prod_app", "ipam": {}, "internal": True},
            "data": {"name": "kanakku-prod_data", "ipam": {}, "internal": True},
        },
        "services": {
            "postgres": _hardened(
                image=f"pgvector/pgvector:pg18@{DIGEST}",
                cap_add=list(POSTGRES_CAPS),
                environment={
                    "POSTGRES_PASSWORD_FILE": "/run/secrets/pg_superuser_password"
                },
                networks={"data": None},
                healthcheck={"test": ["CMD", "pg_isready"]},
                logging=_rotated_logs(),
            ),
            "migrate": _hardened(
                image="kanakku/api:dev",
                pull_policy="never",
                user="10001:10001",
                environment={**app_env, "KANAKKU_DB_USER": "kanakku_migrator"},
                networks={"data": None},
                logging=_rotated_logs(),
            ),
            "api": _hardened(
                image="kanakku/api:dev",
                pull_policy="never",
                user="10001:10001",
                environment={**app_env, "KANAKKU_DB_USER": "kanakku_api"},
                networks={"app": None, "data": None},
                healthcheck={"test": ["CMD", "python", "-c", "..."]},
                logging=_rotated_logs(),
            ),
            "caddy": _hardened(
                image="kanakku/caddy-web:dev",
                pull_policy="never",
                user="10002:10002",
                environment={
                    "KANAKKU_HOSTNAME": "kanakku.localhost",
                    "KANAKKU_TLS_MODE": "internal",
                },
                ports=[
                    _port("443", 8443, "127.0.0.1"),
                    _port("80", 8080, "127.0.0.1"),
                ],
                networks={"edge": None, "app": None},
                healthcheck={"test": ["CMD", "wget", "..."]},
                logging=_rotated_logs(),
            ),
        },
    }


def _about(violations: list[str], service: str, *words: str) -> bool:
    """Whether some violation names `service` and contains every word."""
    return any(
        v.startswith(f"{service}:") and all(w in v for w in words) for v in violations
    )


def test_policy_accepts_valid_config():
    assert policy.check_policy(valid_config()) == []


# --- Rule 1: only caddy publishes, and only on the bind address ---


def test_policy_rejects_published_port_on_api():
    config = valid_config()
    config["services"]["api"]["ports"] = [_port("8000", 8000, "127.0.0.1")]

    assert _about(policy.check_policy(config), "api", "ports")


@pytest.mark.parametrize("host_ip", [None, "", "0.0.0.0", "::"])  # noqa: S104
def test_policy_rejects_wildcard_bind(host_ip):
    config = valid_config()
    config["services"]["caddy"]["ports"][0] = _port("443", 8443, host_ip)

    assert _about(policy.check_policy(config), "caddy", "443")


def test_policy_accepts_the_configured_bind_address():
    config = valid_config()
    config["services"]["caddy"]["ports"] = [_port("443", 8443, "10.8.0.2")]

    assert policy.check_policy(config, bind_address="10.8.0.2") == []
    assert _about(policy.check_policy(config), "caddy", "10.8.0.2")


def test_policy_rejects_a_wildcard_bind_address_setting():
    config = valid_config()
    config["services"]["caddy"]["ports"][0] = _port("443", 8443, "0.0.0.0")  # noqa: S104

    violations = policy.check_policy(config, bind_address="0.0.0.0")  # noqa: S104

    assert _about(violations, "caddy", "443")


def test_policy_rejects_host_networking():
    config = valid_config()
    config["services"]["caddy"]["network_mode"] = "host"

    assert _about(policy.check_policy(config), "caddy", "network_mode")


# --- Rule 1b: caddy publishes exactly the expected host ports (`--ports`) ---


def test_policy_accepts_exactly_the_expected_ports():
    assert policy.check_policy(valid_config(), ports=frozenset({443, 80})) == []


def test_policy_rejects_a_port_that_is_not_expected():
    """The e2e stack must never bind 443 or 80, which production and development use."""
    config = valid_config()
    config["services"]["caddy"]["ports"].append(_port("9443", 8443, "127.0.0.1"))

    violations = policy.check_policy(config, ports=frozenset({9443, 80, 443}))
    assert violations == []

    violations = policy.check_policy(config, ports=frozenset({9443}))
    assert sorted(violations) == [
        "caddy: publishes host port 443, which is not expected",
        "caddy: publishes host port 80, which is not expected",
    ]


def test_policy_rejects_a_missing_expected_port():
    violations = policy.check_policy(valid_config(), ports=frozenset({443, 80, 9080}))

    assert violations == ["caddy: does not publish host port 9080"]


def test_policy_expects_the_ports_on_caddy():
    """Rule 1 already refuses a port on any other service."""
    config = valid_config()
    config["services"]["api"]["ports"] = [_port("443", 8000, "127.0.0.1")]
    del config["services"]["caddy"]["ports"][0]

    violations = policy.check_policy(config, ports=frozenset({443, 80}))

    assert _about(violations, "api", "publishes ports")
    assert "caddy: does not publish host port 443" in violations


@pytest.mark.parametrize("published", ["9443-9444", "", "https"])
def test_policy_reports_a_published_value_that_is_not_one_port(published):
    config = valid_config()
    config["services"]["caddy"]["ports"].append(_port(published, 8443, "127.0.0.1"))

    violations = policy.check_policy(config, ports=frozenset({443, 80}))

    assert len(violations) == 1
    assert _about(violations, "caddy", "which is not expected")


def test_policy_does_not_check_the_port_numbers_by_default():
    config = valid_config()
    config["services"]["caddy"]["ports"] = [_port("8443", 8443, "127.0.0.1")]

    assert policy.check_policy(config) == []


# --- Rule 2: no-new-privileges, cap_drop ALL, cap_add within the allow list ---


def test_policy_rejects_missing_cap_drop():
    config = valid_config()
    del config["services"]["api"]["cap_drop"]

    assert _about(policy.check_policy(config), "api", "cap_drop")


def test_policy_rejects_partial_cap_drop():
    config = valid_config()
    config["services"]["caddy"]["cap_drop"] = ["NET_RAW"]

    assert _about(policy.check_policy(config), "caddy", "cap_drop")


@pytest.mark.parametrize(
    ("service", "cap"), [("api", "NET_BIND_SERVICE"), ("postgres", "SYS_ADMIN")]
)
def test_policy_rejects_extra_cap(service, cap):
    config = valid_config()
    config["services"][service].setdefault("cap_add", []).append(cap)

    assert _about(policy.check_policy(config), service, cap)


def test_policy_reads_cap_names_with_the_cap_prefix():
    config = valid_config()
    config["services"]["postgres"]["cap_add"] = [f"CAP_{c}" for c in POSTGRES_CAPS]
    config["services"]["migrate"]["cap_add"] = ["cap_net_raw"]

    violations = policy.check_policy(config)

    assert not _about(violations, "postgres")
    assert _about(violations, "migrate", "NET_RAW")


@pytest.mark.parametrize(
    "security_opt", [[], ["no-new-privileges:false"], ["seccomp:unconfined"]]
)
def test_policy_rejects_missing_no_new_privileges(security_opt):
    config = valid_config()
    config["services"]["caddy"]["security_opt"] = security_opt

    assert _about(policy.check_policy(config), "caddy", "no-new-privileges")


def test_policy_rejects_privileged_mode():
    config = valid_config()
    config["services"]["postgres"]["privileged"] = True

    assert _about(policy.check_policy(config), "postgres", "privileged")


# --- Rule 3: only caddy joins a network that is not internal ---


def test_policy_rejects_service_on_edge():
    config = valid_config()
    config["services"]["api"]["networks"]["edge"] = None

    assert _about(policy.check_policy(config), "api", "edge")


def test_policy_rejects_service_on_the_default_network():
    config = valid_config()
    config["networks"]["default"] = {"name": "kanakku-prod_default", "ipam": {}}
    config["services"]["web-dev"] = _hardened(
        image=f"node:24@{DIGEST}",
        user="1000:1000",
        networks={"default": None},
        logging=_rotated_logs(),
    )

    assert _about(policy.check_policy(config), "web-dev", "default")


# --- Rule 4: app and data are internal ---


@pytest.mark.parametrize("network", ["app", "data"])
@pytest.mark.parametrize("internal", [False, None])
def test_policy_rejects_app_or_data_network_that_is_not_internal(network, internal):
    config = valid_config()
    if internal is None:
        del config["networks"][network]["internal"]
    else:
        config["networks"][network]["internal"] = internal

    violations = policy.check_policy(config)

    assert any(v.startswith(f"network {network}:") for v in violations)


@pytest.mark.parametrize("network", ["app", "data"])
def test_policy_rejects_missing_app_or_data_network(network):
    config = valid_config()
    del config["networks"][network]
    for service in config["services"].values():
        service["networks"].pop(network, None)

    violations = policy.check_policy(config)

    assert any(v.startswith(f"network {network}:") for v in violations)


# --- Rule 5: no literal secret in the environment ---


@pytest.mark.parametrize(
    "key",
    [
        "KANAKKU_DB_PASSWORD",
        "KANAKKU_APP_ENCRYPTION_KEY",
        "CLIENT_SECRET",
        "api_token",
    ],
)
def test_policy_rejects_literal_password_env(key):
    config = valid_config()
    config["services"]["api"]["environment"][key] = "not-a-real-value"

    assert _about(policy.check_policy(config), "api", key)


def test_policy_ignores_secret_file_paths_in_env():
    config = valid_config()
    config["services"]["api"]["environment"]["KANAKKU_TOKEN_FILE"] = "/run/secrets/t"

    assert policy.check_policy(config) == []


# --- Rule 6: own images are never pulled, third-party images are pinned by digest ---


@pytest.mark.parametrize("service", ["migrate", "api", "caddy"])
@pytest.mark.parametrize("pull_policy", [None, "missing", "always", "build"])
def test_policy_rejects_kanakku_image_without_pull_never(service, pull_policy):
    """Only make build makes kanakku/ images; Docker Hub's kanakku/ is not ours."""
    config = valid_config()
    if pull_policy is None:
        del config["services"][service]["pull_policy"]
    else:
        config["services"][service]["pull_policy"] = pull_policy

    violations = policy.check_policy(config)

    assert len(violations) == 1, violations
    assert _about(violations, service, "pull_policy", "never")


@pytest.mark.parametrize(
    "image",
    [
        "pgvector/pgvector:pg18",
        "pgvector/pgvector@sha256:abc",
        "registry.example/kanakku/api:dev",
    ],
)
def test_policy_rejects_unpinned_third_party_image(image):
    config = valid_config()
    config["services"]["postgres"]["image"] = image

    assert _about(policy.check_policy(config), "postgres", "sha256")


# --- Rule 7: a user, except where the image entrypoint must start as root ---


def test_policy_rejects_missing_user():
    config = valid_config()
    del config["services"]["api"]["user"]

    assert _about(policy.check_policy(config), "api", "user")


@pytest.mark.parametrize("user", ["root", "0", "0:0", "root:10001", ""])
def test_policy_rejects_root_user(user):
    config = valid_config()
    config["services"]["caddy"]["user"] = user

    assert _about(policy.check_policy(config), "caddy", "user")


# --- Rule 8: health checks ---


@pytest.mark.parametrize("service", ["postgres", "api", "caddy"])
def test_policy_rejects_missing_healthcheck(service):
    config = valid_config()
    del config["services"][service]["healthcheck"]

    assert _about(policy.check_policy(config), service, "health")


@pytest.mark.parametrize(
    "healthcheck", [{"disable": True, "test": ["CMD", "true"]}, {"test": ["NONE"]}]
)
def test_policy_rejects_disabled_healthcheck(healthcheck):
    config = valid_config()
    config["services"]["api"]["healthcheck"] = healthcheck

    assert _about(policy.check_policy(config), "api", "health")


def test_policy_rejects_missing_required_service():
    config = valid_config()
    del config["services"]["caddy"]

    assert _about(policy.check_policy(config), "caddy", "health")


# --- Rule 9: json-file logs with rotation ---

SERVICES = ["postgres", "migrate", "api", "caddy"]


def _only_violation(violations: list[str], service: str, *words: str) -> None:
    """Assert that the one and only violation names `service` and has every word."""
    assert len(violations) == 1, violations
    assert _about(violations, service, *words), violations


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("shape", ["absent", "empty"])
def test_policy_rejects_missing_logging(service, shape):
    config = valid_config()
    if shape == "absent":
        del config["services"][service]["logging"]
    else:
        config["services"][service]["logging"] = {}

    _only_violation(policy.check_policy(config), service, "logging", "json-file")


def test_policy_rejects_missing_logging_on_a_service_outside_the_four():
    """The rule covers every service, such as web-dev, not only the health-checked."""
    config = valid_config()
    config["services"]["web-dev"] = _hardened(
        image=f"node:24@{DIGEST}", user="1000:1000", networks={"app": None}
    )

    _only_violation(policy.check_policy(config), "web-dev", "logging")


@pytest.mark.parametrize("service", SERVICES)
def test_policy_rejects_logging_without_max_size(service):
    config = valid_config()
    del config["services"][service]["logging"]["options"]["max-size"]

    _only_violation(policy.check_policy(config), service, "logging", "max-size")


@pytest.mark.parametrize("service", SERVICES)
def test_policy_rejects_logging_without_max_file(service):
    config = valid_config()
    del config["services"][service]["logging"]["options"]["max-file"]

    _only_violation(policy.check_policy(config), service, "logging", "max-file")


def test_policy_rejects_logging_without_options():
    config = valid_config()
    del config["services"]["api"]["logging"]["options"]

    violations = policy.check_policy(config)

    _only_violation(violations, "api", "logging", "max-size", "max-file")


@pytest.mark.parametrize("service", SERVICES)
def test_policy_rejects_logging_driver_none(service):
    """Driver none turns the logs off, so nothing is kept and nothing can be read."""
    config = valid_config()
    config["services"][service]["logging"]["driver"] = "none"

    _only_violation(policy.check_policy(config), service, "logging", "none")


@pytest.mark.parametrize("driver", ["local", "journald", "syslog", ""])
def test_policy_rejects_a_logging_driver_that_is_not_json_file(driver):
    config = valid_config()
    config["services"]["caddy"]["logging"]["driver"] = driver

    _only_violation(policy.check_policy(config), "caddy", "logging", "json-file")


def test_policy_rejects_logging_with_options_but_no_driver():
    """Without a driver, Docker uses the daemon default, which may not rotate."""
    config = valid_config()
    del config["services"]["api"]["logging"]["driver"]

    _only_violation(policy.check_policy(config), "api", "logging", "driver")


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize(
    "size", ["0m", "00m", "01m", "ten", "10", "", "10x", "-1m", "1.5m", "m", "10m\n"]
)
def test_policy_rejects_invalid_max_size(service, size):
    config = valid_config()
    config["services"][service]["logging"]["options"]["max-size"] = size

    _only_violation(policy.check_policy(config), service, "max-size", repr(size))


@pytest.mark.parametrize("size", ["1k", "100K", "10m", "10M", "512m", "1g", "2G"])
def test_policy_accepts_any_size_with_a_k_m_or_g_unit(size):
    config = valid_config()
    config["services"]["api"]["logging"]["options"]["max-size"] = size

    assert policy.check_policy(config) == []


@pytest.mark.parametrize("count", ["0", "-1", "ten", "", "1.5", "3 ", "03x"])
def test_policy_rejects_invalid_max_file(count):
    config = valid_config()
    config["services"]["postgres"]["logging"]["options"]["max-file"] = count

    _only_violation(policy.check_policy(config), "postgres", "max-file", repr(count))


@pytest.mark.parametrize("count", ["1", "3", "10", "07"])
def test_policy_accepts_any_max_file_of_one_or_more(count):
    config = valid_config()
    config["services"]["api"]["logging"]["options"]["max-file"] = count

    assert policy.check_policy(config) == []


def test_policy_names_every_logging_problem_of_a_service_in_one_violation():
    config = valid_config()
    config["services"]["api"]["logging"] = {
        "driver": "none",
        "options": {"max-size": "ten"},
    }

    violations = policy.check_policy(config)

    _only_violation(violations, "api", "none", "max-size", "max-file")


# --- main ---


def _main(monkeypatch, config: dict[str, Any], *args: str) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(config)))
    return policy.main(list(args))


def test_main_passes_a_valid_config(monkeypatch, capsys):
    assert _main(monkeypatch, valid_config()) == 0
    assert "no violations" in capsys.readouterr().out


def test_main_lists_every_violation_and_fails(monkeypatch, capsys):
    config = valid_config()
    config["services"]["api"]["ports"] = [_port("8000", 8000, "127.0.0.1")]
    del config["services"]["migrate"]["user"]

    assert _main(monkeypatch, config) == 1

    err = capsys.readouterr().err
    assert "api:" in err
    assert "migrate:" in err


def test_main_takes_the_bind_address(monkeypatch):
    config = valid_config()
    config["services"]["caddy"]["ports"] = [_port("443", 8443, "10.8.0.2")]

    assert _main(monkeypatch, config, "--bind-address", "10.8.0.2") == 0


def test_main_takes_the_expected_ports(monkeypatch, capsys):
    assert _main(monkeypatch, valid_config(), "--ports", "443,80") == 0
    assert _main(monkeypatch, valid_config(), "--ports", "9443,9080") == 1

    err = capsys.readouterr().err
    assert "caddy: does not publish host port 9443" in err
    assert "host port 443" in err


@pytest.mark.parametrize("value", ["", "443,", "https", "443;80", "0", "65536", "-1"])
def test_main_refuses_a_malformed_port_list(monkeypatch, capsys, value):
    with pytest.raises(SystemExit) as stop:
        _main(monkeypatch, valid_config(), "--ports", value)

    assert stop.value.code == 2
    assert "--ports" in capsys.readouterr().err


def test_main_fails_closed_on_input_that_is_not_a_config(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("[]"))

    assert policy.main([]) == 2
    assert capsys.readouterr().err
