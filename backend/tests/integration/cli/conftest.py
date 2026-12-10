"""Fixtures for the admin CLI tests (Task 16).

The CLI is an admin tool that connects as kanakku_migrator (ARCHITECTURE 11.4), so these
tests run it as that role. `main` reads its settings through `cli.load_settings`; the
`run_cli` fixture points that at the worker's database with the migrator's password, and
at an app key file that holds the same key as the `sealer` fixture. It returns the exit
code and what the command wrote, so a test checks the whole path from the argument list.
"""

import base64
import contextvars
import io
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from kanakku.entrypoints import cli
from kanakku.platform.config import Settings, load_settings
from tests.integration.harness import MIGRATOR, role_url

# `Sealer({1: b"\x01" * 32}, 1)`, the `sealer` fixture, written as the app key file.
APP_KEY_FILE = "1:" + base64.b64encode(b"\x01" * 32).decode("ascii")


@dataclass(frozen=True)
class CliRun:
    code: int
    out: str
    err: str


RunCli = Callable[..., CliRun]


def settings_for(worker_db: str, secrets_dir: Path, *, app_key: bool) -> Settings:
    url = role_url(MIGRATOR, worker_db)
    (secrets_dir / "kanakku_db_password").write_text(url.password or "")
    if app_key:
        (secrets_dir / "kanakku_app_encryption_key").write_text(APP_KEY_FILE)
    environ = {
        "KANAKKU_ENVIRONMENT": "test",
        "KANAKKU_PUBLIC_ORIGIN": "https://kanakku.test",
        "KANAKKU_DB_HOST": str(url.host),
        "KANAKKU_DB_PORT": str(url.port),
        "KANAKKU_DB_NAME": worker_db,
        "KANAKKU_DB_USER": MIGRATOR,
    }
    return load_settings(secrets_dir=secrets_dir, environ=environ)


@pytest.fixture
def run_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    worker_db: str,
    tmp_path: Path,
) -> RunCli:
    """Run `cli.main(argv)` as the migrator on the worker database.

    `run(*argv, stdin="...", app_key=False)`: `stdin` replaces standard input, and
    `app_key=False` leaves the app key file out.
    """

    def run(*argv: str, stdin: str | None = None, app_key: bool = True) -> CliRun:
        settings = settings_for(worker_db, tmp_path, app_key=app_key)
        monkeypatch.setattr(cli, "load_settings", lambda: settings)
        if stdin is not None:
            monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        # A command stores the correlation ID it generates in its context, which is the
        # whole process for the real CLI. Here it gets a copy of the test's context, so
        # the ID does not stay in the worker's main context for the tests after it.
        code = contextvars.copy_context().run(cli.main, list(argv))
        captured = capsys.readouterr()
        return CliRun(code=code, out=captured.out, err=captured.err)

    return run
