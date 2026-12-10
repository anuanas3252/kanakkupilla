"""The admin CLI: create-owner, revoke-sessions, maintenance on|off (Task 16, AD-23).

Every test runs `cli.main` as kanakku_migrator on the worker database (the `run_cli`
fixture), the role the `migrate` service uses. Rows are read back as the migrator, which
bypasses RLS, so a test sees what the CLI wrote for any owner. Maintenance state is read
as kanakku_api, the role that has to obey it.

The secrets are the password, the recovery codes and the TOTP secret. The tests check
that none of them reaches the audit trail, a log record, or the error output.
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, text

from kanakku.kernel.ids import new_id
from kanakku.modules.identity import commands
from kanakku.modules.identity.domain.passwords import verify_password
from kanakku.modules.identity.domain.recovery import verify_recovery_code
from kanakku.platform.db.maintenance import MaintenanceState, maintenance_state
from kanakku.platform.security.crypto import DecryptionFailed, Sealer
from tests.factories.identity import seed_owner
from tests.integration.cli.conftest import RunCli

OWNERS = text("SELECT id, login, password_hash, totp_secret_ct FROM identity.owners")
RECOVERY_CODES = text(
    "SELECT code_hash, used_at FROM identity.recovery_codes ORDER BY created_at, id"
)
AUDIT = text(
    "SELECT owner_id, actor, action, result, object_type, object_id, details"
    " FROM audit.events ORDER BY occurred_at, id"
)
SESSIONS = text("SELECT id, revoked_at FROM identity.sessions")
INSERT_SESSION = text(
    "INSERT INTO identity.sessions (id, owner_id, token_hash, created_at, last_seen_at,"
    " absolute_expires_at, revoked_at, user_agent_class)"
    " VALUES (:id, :owner_id, :token_hash, :at, :at, :expires, :revoked_at, 'other')"
)

LOGIN = "owner"
PASSWORD = "correct horse battery"
SHOWN_ONCE = "Store these now. They are shown once."
JSON_KEYS = {"owner_id", "login", "totp_secret", "provisioning_uri", "recovery_codes"}
CODE_PATTERN = re.compile(r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}")
BASE32 = re.compile(r"[A-Z2-7]{32}")
T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
REVOKED_EARLIER = datetime(2026, 12, 9, 8, 0, tzinfo=UTC)


def rows(engine: Engine, statement: Any) -> list[Any]:
    with engine.connect() as conn:
        return list(conn.execute(statement).all())


def create_owner_json(run_cli: RunCli) -> dict[str, Any]:
    result = run_cli(
        "create-owner",
        "--login",
        LOGIN,
        "--password-stdin",
        "--output",
        "json",
        stdin=PASSWORD + "\n",
    )
    assert result.code == 0, result.err
    created: dict[str, Any] = json.loads(result.out)
    return created


def add_session(engine: Engine, owner_id: UUID, *, revoked_at: datetime | None) -> UUID:
    session_id = new_id()
    with engine.begin() as conn:
        conn.execute(
            INSERT_SESSION,
            {
                "id": session_id,
                "owner_id": owner_id,
                "token_hash": hashlib.sha256(session_id.bytes).digest(),
                "at": T0,
                "expires": datetime(2026, 12, 10, 22, 0, tzinfo=UTC),
                "revoked_at": revoked_at,
            },
        )
    return session_id


# --- create-owner ---------------------------------------------------------------------


def test_create_owner_json_output(run_cli, migrator_engine, sealer: Sealer):
    created = create_owner_json(run_cli)

    # The output is the five keys of the plan, and nothing else.
    assert set(created) == JSON_KEYS
    assert created["login"] == LOGIN
    assert BASE32.fullmatch(created["totp_secret"])
    assert created["provisioning_uri"].startswith("otpauth://totp/")
    assert created["totp_secret"] in created["provisioning_uri"]
    assert "issuer=Kanakkupilla" in created["provisioning_uri"]
    codes = created["recovery_codes"]
    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert all(CODE_PATTERN.fullmatch(code) for code in codes)

    # One owner. The password is stored as an Argon2id hash that verifies.
    [owner] = rows(migrator_engine, OWNERS)
    assert str(owner.id) == created["owner_id"]
    assert owner.login == LOGIN
    assert owner.password_hash != PASSWORD
    assert owner.password_hash.startswith("$argon2id$")
    assert verify_password(owner.password_hash, PASSWORD)

    # The TOTP secret is sealed with the owner's AAD, and only the sealer opens it.
    assert created["totp_secret"].encode("ascii") not in owner.totp_secret_ct
    # The AAD is spelled out, so a change to `totp_aad` cannot hide from this test.
    expected_aad = owner.id.bytes + b"/totp"
    other_aad = new_id().bytes + b"/totp"
    opened = sealer.open(owner.totp_secret_ct, aad=expected_aad)
    assert opened == created["totp_secret"].encode("ascii")
    with pytest.raises(DecryptionFailed):
        sealer.open(owner.totp_secret_ct, aad=other_aad)

    # Ten unused hashes, none of them a plain code, each of them one printed code.
    stored = rows(migrator_engine, RECOVERY_CODES)
    assert len(stored) == 10
    assert all(row.used_at is None for row in stored)
    hashes = [row.code_hash for row in stored]
    assert not set(hashes) & set(codes)
    assert all(hash_.startswith("$argon2id$") for hash_ in hashes)
    for code in codes:
        assert any(verify_recovery_code(hash_, code) for hash_ in hashes)


def test_create_owner_writes_one_cli_audit_event(run_cli, migrator_engine):
    created = create_owner_json(run_cli)

    [event] = rows(migrator_engine, AUDIT)
    owner_id = UUID(created["owner_id"])
    assert event.owner_id == owner_id
    assert event.actor == "cli"
    assert event.action == "cli.owner_created"
    assert event.result == "success"
    assert event.object_type == "identity.owner"
    assert event.object_id == owner_id
    assert event.details == {}


def test_create_owner_normalises_the_login(run_cli, migrator_engine):
    result = run_cli(
        "create-owner",
        "--login",
        "  Owner.One ",
        "--password-stdin",
        "--output",
        "json",
        stdin=PASSWORD + "\n",
    )

    assert result.code == 0, result.err
    assert json.loads(result.out)["login"] == "owner.one"
    [owner] = rows(migrator_engine, OWNERS)
    assert owner.login == "owner.one"


def test_create_owner_text_output_shows_the_codes_once(run_cli):
    result = run_cli(
        "create-owner", "--login", LOGIN, "--password-stdin", stdin=PASSWORD + "\n"
    )

    assert result.code == 0, result.err
    lines = result.out.splitlines()
    assert lines.count(SHOWN_ONCE) == 1
    below = "\n".join(lines[lines.index(SHOWN_ONCE) + 1 :])
    codes = CODE_PATTERN.findall(below)
    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert re.search(r"^TOTP secret: [A-Z2-7]{32}$", below, re.MULTILINE)
    assert "otpauth://totp/" in below
    assert PASSWORD not in result.out
    assert result.err == ""


def test_create_owner_without_the_flag_prompts_twice(
    run_cli, migrator_engine, monkeypatch
):
    prompts: list[str] = []
    answers = iter([PASSWORD, PASSWORD])

    def fake_getpass(prompt: str = "") -> str:
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("getpass.getpass", fake_getpass)

    result = run_cli("create-owner", "--login", LOGIN, "--output", "json")

    assert result.code == 0, result.err
    assert len(prompts) == 2
    [owner] = rows(migrator_engine, OWNERS)
    assert verify_password(owner.password_hash, PASSWORD)


def test_create_owner_prompts_that_differ_exit_4(run_cli, migrator_engine, monkeypatch):
    answers = iter([PASSWORD, PASSWORD + "x"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))

    result = run_cli("create-owner", "--login", LOGIN)

    assert result.code == 4
    assert "do not match" in result.err
    assert rows(migrator_engine, OWNERS) == []


def test_create_owner_twice_exits_3(run_cli, migrator_engine):
    first = create_owner_json(run_cli)

    second = run_cli(
        "create-owner",
        "--login",
        "second",
        "--password-stdin",
        stdin="another long password\n",
    )

    assert second.code == 3
    assert second.out == ""
    assert "owner already exists" in second.err
    # The first owner is untouched, and the refused attempt left no row or event.
    [owner] = rows(migrator_engine, OWNERS)
    assert str(owner.id) == first["owner_id"]
    assert len(rows(migrator_engine, RECOVERY_CODES)) == 10
    assert len(rows(migrator_engine, AUDIT)) == 1


def test_create_owner_race_is_stopped_by_the_unique_index(
    run_cli, migrator_engine, sealer: Sealer, monkeypatch
):
    """Two create-owner runs can both pass the check; the index lets only one win."""
    first = create_owner_json(run_cli)
    monkeypatch.setattr(commands, "_owner_exists", lambda unit: False)

    second = run_cli(
        "create-owner",
        "--login",
        "second",
        "--password-stdin",
        stdin="another long password\n",
    )

    assert second.code == 3
    assert "owner already exists" in second.err
    [owner] = rows(migrator_engine, OWNERS)
    assert str(owner.id) == first["owner_id"]
    # The failed insert rolled back with its recovery codes and its audit event.
    assert len(rows(migrator_engine, RECOVERY_CODES)) == 10
    assert len(rows(migrator_engine, AUDIT)) == 1


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("short", "at least 12"),
        ("", "at least 12"),
        ("x" * 1025, "at most 1,024"),
        ("long enough \ud800 password", "valid characters"),
    ],
)
def test_create_owner_rejects_an_invalid_password_exits_4(
    run_cli, migrator_engine, password, message
):
    result = run_cli(
        "create-owner", "--login", LOGIN, "--password-stdin", stdin=password + "\n"
    )

    assert result.code == 4
    assert result.out == ""
    assert message in result.err
    assert "password" in result.err
    assert password == "" or password not in result.err
    assert rows(migrator_engine, OWNERS) == []
    assert rows(migrator_engine, AUDIT) == []


def test_create_owner_rejects_short_password_exits_4(run_cli, migrator_engine):
    result = run_cli(
        "create-owner", "--login", LOGIN, "--password-stdin", stdin="too short\n"
    )

    assert result.code == 4
    assert rows(migrator_engine, OWNERS) == []


def test_create_owner_rejects_an_invalid_login_exits_4(run_cli, migrator_engine):
    result = run_cli(
        "create-owner", "--login", "a b", "--password-stdin", stdin=PASSWORD + "\n"
    )

    assert result.code == 4
    assert "login" in result.err
    assert rows(migrator_engine, OWNERS) == []


def test_create_owner_needs_the_app_key_exits_1(run_cli, migrator_engine):
    result = run_cli(
        "create-owner",
        "--login",
        LOGIN,
        "--password-stdin",
        stdin=PASSWORD + "\n",
        app_key=False,
    )

    assert result.code == 1
    assert "app_encryption_key is required" in result.err
    assert rows(migrator_engine, OWNERS) == []


def test_create_owner_leaves_no_secret_in_audit_logs_or_errors(
    run_cli, migrator_engine, caplog
):
    caplog.set_level(0)
    created = create_owner_json(run_cli)
    failed = run_cli(
        "create-owner", "--login", LOGIN, "--password-stdin", stdin=PASSWORD + "\n"
    )

    secrets = [PASSWORD, created["totp_secret"], *created["recovery_codes"]]
    with migrator_engine.connect() as conn:
        audit_text = " ".join(
            str(value) for row in conn.execute(AUDIT).all() for value in row
        )
    assert failed.code == 3
    for secret in secrets:
        assert secret not in audit_text
        assert secret not in caplog.text
        assert secret not in failed.err


# --- revoke-sessions ------------------------------------------------------------------


def test_revoke_sessions_revokes_all(run_cli, migrator_engine, sealer: Sealer):
    owner = seed_owner(migrator_engine, sealer)
    first = add_session(migrator_engine, owner.owner_id, revoked_at=None)
    second = add_session(migrator_engine, owner.owner_id, revoked_at=None)
    already = add_session(migrator_engine, owner.owner_id, revoked_at=REVOKED_EARLIER)

    before = datetime.now(UTC)
    result = run_cli("revoke-sessions")

    assert result.code == 0, result.err
    assert "Revoked 2 sessions." in result.out
    by_id = {row.id: row.revoked_at for row in rows(migrator_engine, SESSIONS)}
    assert set(by_id) == {first, second, already}
    assert by_id[first] is not None
    assert by_id[second] is not None
    assert by_id[first] >= before  # the CLI stamped the time of the run
    assert by_id[second] >= before
    # A session revoked earlier keeps the time it was revoked.
    assert by_id[already] == REVOKED_EARLIER

    [event] = rows(migrator_engine, AUDIT)
    assert event.owner_id == owner.owner_id
    assert event.actor == "cli"
    assert event.action == "cli.sessions_revoked"
    assert event.result == "success"
    assert event.details == {"revoked": 2}


def test_revoke_sessions_with_none_open_still_audits(
    run_cli, migrator_engine, sealer: Sealer
):
    owner = seed_owner(migrator_engine, sealer)

    result = run_cli("revoke-sessions")

    assert result.code == 0, result.err
    assert "Revoked 0 sessions." in result.out
    [event] = rows(migrator_engine, AUDIT)
    assert event.owner_id == owner.owner_id
    assert event.details == {"revoked": 0}


def test_revoke_sessions_says_session_for_one(run_cli, migrator_engine, sealer: Sealer):
    owner = seed_owner(migrator_engine, sealer)
    add_session(migrator_engine, owner.owner_id, revoked_at=None)

    assert "Revoked 1 session." in run_cli("revoke-sessions").out


# --- maintenance ----------------------------------------------------------------------


def api_state(api_engine: Engine) -> MaintenanceState:
    with api_engine.connect() as conn:
        return maintenance_state(conn)


def test_maintenance_on_off_writes_audit(
    run_cli, migrator_engine, api_engine, sealer: Sealer
):
    owner = seed_owner(migrator_engine, sealer)

    on = run_cli("maintenance", "on", "--reason", "restoring a backup")

    assert on.code == 0, on.err
    assert api_state(api_engine) == MaintenanceState(
        enabled=True, reason="restoring a backup"
    )

    off = run_cli("maintenance", "off")

    assert off.code == 0, off.err
    assert api_state(api_engine) == MaintenanceState(enabled=False, reason=None)
    events = rows(migrator_engine, AUDIT)
    assert [event.action for event in events] == [
        "cli.maintenance_changed",
        "cli.maintenance_changed",
    ]
    assert all(event.owner_id == owner.owner_id for event in events)
    assert all(event.actor == "cli" for event in events)
    assert all(event.result == "success" for event in events)
    assert [event.details for event in events] == [
        {"enabled": True},
        {"enabled": False},
    ]


def test_maintenance_on_without_a_reason(run_cli, api_engine, migrator_engine, sealer):
    seed_owner(migrator_engine, sealer)

    result = run_cli("maintenance", "on")

    assert result.code == 0, result.err
    assert api_state(api_engine) == MaintenanceState(enabled=True, reason=None)


def test_maintenance_reason_stays_out_of_the_audit_trail(
    run_cli, migrator_engine, sealer: Sealer, caplog
):
    seed_owner(migrator_engine, sealer)
    caplog.set_level(0)

    run_cli("maintenance", "on", "--reason", "moving to a new host")

    with migrator_engine.connect() as conn:
        audit_text = " ".join(
            str(value) for row in conn.execute(AUDIT).all() for value in row
        )
    assert "moving to a new host" not in audit_text
    assert "moving to a new host" not in caplog.text


@pytest.mark.parametrize("reason", ["x" * 201, "two\nlines", "nul\x00byte"])
def test_maintenance_rejects_a_bad_reason_exits_4(
    run_cli, migrator_engine, api_engine, sealer: Sealer, reason
):
    seed_owner(migrator_engine, sealer)

    result = run_cli("maintenance", "on", "--reason", reason)

    assert result.code == 4
    assert "reason" in result.err
    assert api_state(api_engine).enabled is False
    assert rows(migrator_engine, AUDIT) == []


# --- no owner yet ---------------------------------------------------------------------


def test_actions_before_an_owner_exists_succeed_without_an_audit_event(
    run_cli, migrator_engine, api_engine
):
    revoked = run_cli("revoke-sessions")
    on = run_cli("maintenance", "on", "--reason", "setting up")
    on_state = api_state(api_engine)
    off = run_cli("maintenance", "off")

    assert (revoked.code, on.code, off.code) == (0, 0, 0)
    assert "Revoked 0 sessions." in revoked.out
    assert on_state == MaintenanceState(enabled=True, reason="setting up")
    assert api_state(api_engine) == MaintenanceState(enabled=False, reason=None)
    assert rows(migrator_engine, AUDIT) == []
