"""The admin CLI: create-owner, revoke-sessions, and maintenance on|off (AD-23).

    kanakku-cli create-owner --login LOGIN [--password-stdin] [--output text|json]
    kanakku-cli revoke-sessions
    kanakku-cli maintenance on [--reason TEXT]
    kanakku-cli maintenance off

It is an admin tool. It runs through the `migrate` service as kanakku_migrator, which
may insert the owner (the API role may not) and change the maintenance flag. It reads
the same settings and secret files as the other entrypoints.

Exit codes: 0 success, 1 failure (settings, key or database), 2 usage, 3 the owner
already exists, 4 invalid input.

The password is never an argument: a command line shows in `ps` and in shell history.
It comes from a prompt (asked twice) or, with `--password-stdin`, from one line of
standard input. Nothing here logs, and nothing prints the password. `create-owner`
prints the TOTP secret and the recovery codes once, and keeps no copy.
"""

import argparse
import getpass
import json
import sys
from collections.abc import Callable, Sequence
from typing import Final

from pydantic import ValidationError

from kanakku.kernel.clock import SystemClock
from kanakku.kernel.errors import Conflict, FieldError, ValidationFailed
from kanakku.modules.identity.public.commands import (
    OwnerCreated,
    create_owner,
    revoke_all_sessions_admin,
    set_maintenance_admin,
)
from kanakku.platform.config import (
    ConfigError,
    Settings,
    database_url,
    load_settings,
    require_app_key,
)
from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.uow import UowFactory, make_uow_factory
from kanakku.platform.security.crypto import Sealer, sealer_from_secret

EXIT_OK: Final = 0
EXIT_FAILURE: Final = 1
EXIT_USAGE: Final = 2
EXIT_OWNER_EXISTS: Final = 3
EXIT_INVALID: Final = 4

# Generous: the migrator has no role-level timeout, and a command runs few statements.
CLI_STATEMENT_TIMEOUT_MS: Final = 30_000
APPLICATION_NAME: Final = "kanakku-cli"
SHOWN_ONCE: Final = "Store these now. They are shown once."
_OWNER_EXISTS_CODE: Final = "owner_exists"

Handler = Callable[[argparse.Namespace, Settings, UowFactory], int]


def _build_parser() -> argparse.ArgumentParser:
    # No abbreviations: `--pass` must not quietly mean `--password-stdin`.
    parser = argparse.ArgumentParser(
        prog="kanakku-cli",
        description="Kanakkupilla admin commands. Run them as kanakku_migrator.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    create = commands.add_parser(
        "create-owner",
        help="create the single owner and show the TOTP secret and codes once",
        allow_abbrev=False,
    )
    create.add_argument("--login", required=True, help="the owner's login name")
    create.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the password from one line of standard input, not a prompt",
    )
    create.add_argument("--output", choices=("text", "json"), default="text")

    commands.add_parser(
        "revoke-sessions", help="revoke every session", allow_abbrev=False
    )

    maintenance = commands.add_parser(
        "maintenance", help="turn maintenance mode on or off", allow_abbrev=False
    )
    states = maintenance.add_subparsers(dest="state", required=True, metavar="STATE")
    on = states.add_parser(
        "on", help="reject unsafe requests with 503", allow_abbrev=False
    )
    on.add_argument("--reason", help="one line of text for the operator")
    states.add_parser("off", help="accept requests again", allow_abbrev=False)
    return parser


def _fail(message: str) -> int:
    sys.stderr.write(f"error: {message}\n")
    return EXIT_FAILURE


def _report_invalid(error: ValidationFailed) -> int:
    """Write what is wrong with the input. Messages never hold the input itself."""
    if not error.errors:
        sys.stderr.write(f"error: {error.detail or 'invalid input'}\n")
    for field_error in error.errors:
        field = ".".join(str(part) for part in field_error.loc)
        sys.stderr.write(f"error: {field}: {field_error.message}\n")
    return EXIT_INVALID


def _sealer(settings: Settings) -> Sealer:
    key = require_app_key(settings)
    try:
        return sealer_from_secret(key)
    except ValueError as error:
        # The message names a line number only, never the key.
        message = f"app_encryption_key is invalid ({error})"
        raise ConfigError(message) from None


def _read_password(*, from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().removesuffix("\n").removesuffix("\r")
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat the password: ")
    if first != second:
        raise ValidationFailed(
            errors=[
                FieldError(("password",), "mismatch", "The passwords do not match.")
            ]
        )
    return first


def _render_json(created: OwnerCreated) -> str:
    return json.dumps(
        {
            "owner_id": str(created.owner_id),
            "login": created.login,
            "totp_secret": created.totp_secret,
            "provisioning_uri": created.provisioning_uri,
            "recovery_codes": created.recovery_codes,
        }
    )


def _render_text(created: OwnerCreated) -> str:
    lines = [
        f"Owner created: {created.login}",
        "",
        SHOWN_ONCE,
        "",
        f"TOTP secret: {created.totp_secret}",
        f"Provisioning URI: {created.provisioning_uri}",
        "",
        "Recovery codes:",
        *(f"  {code}" for code in created.recovery_codes),
    ]
    return "\n".join(lines)


def _run_create_owner(
    args: argparse.Namespace, settings: Settings, uow: UowFactory
) -> int:
    # Check the key before the prompt, so a missing key costs no typing.
    sealer = _sealer(settings)
    password = _read_password(from_stdin=args.password_stdin)
    created = create_owner(
        uow, sealer, SystemClock(), login=args.login, password=password
    )
    rendered = _render_json(created) if args.output == "json" else _render_text(created)
    sys.stdout.write(rendered + "\n")
    return EXIT_OK


def _run_revoke_sessions(
    args: argparse.Namespace, settings: Settings, uow: UowFactory
) -> int:
    revoked = revoke_all_sessions_admin(uow, SystemClock())
    noun = "session" if revoked == 1 else "sessions"
    sys.stdout.write(f"Revoked {revoked} {noun}.\n")
    return EXIT_OK


def _run_maintenance(
    args: argparse.Namespace, settings: Settings, uow: UowFactory
) -> int:
    enabled = args.state == "on"
    set_maintenance_admin(uow, enabled=enabled, reason=getattr(args, "reason", None))
    sys.stdout.write(f"Maintenance mode is {'on' if enabled else 'off'}.\n")
    return EXIT_OK


_HANDLERS: Final[dict[str, Handler]] = {
    "create-owner": _run_create_owner,
    "revoke-sessions": _run_revoke_sessions,
    "maintenance": _run_maintenance,
}


def _run(args: argparse.Namespace, settings: Settings) -> int:
    engine = create_db_engine(
        database_url(settings), pool_size=1, application_name=APPLICATION_NAME
    )
    try:
        uow = make_uow_factory(engine, statement_timeout_ms=CLI_STATEMENT_TIMEOUT_MS)
        return _HANDLERS[args.command](args, settings, uow)
    except ValidationFailed as error:
        return _report_invalid(error)
    except Conflict as error:
        if error.code != _OWNER_EXISTS_CODE:
            raise
        sys.stderr.write(f"error: {error.detail}\n")
        return EXIT_OWNER_EXISTS
    except ConfigError as error:
        return _fail(str(error))
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run one admin command and return its exit code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        # argparse exits on a usage error (2) and after --help (0).
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    try:
        settings = load_settings()
    except ConfigError as error:
        return _fail(str(error))
    except ValidationError as error:
        # Names the settings only: the error details can hold the raw secret input.
        fields = {".".join(map(str, e["loc"])) for e in error.errors()}
        names = ", ".join(sorted(fields))
        return _fail(f"invalid settings: {names}")
    return _run(args, settings)


if __name__ == "__main__":
    raise SystemExit(main())
