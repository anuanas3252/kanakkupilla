"""Create the secret files for one environment under infra/secrets/<env>/.

Usage: python3 infra/scripts/setup_secrets.py --env {dev,test,prod} [--root DIR]

The directory is mode 0700 and every file is mode 0600 (ARCHITECTURE 11.5). The
script never overwrites a file: it creates only the missing ones and prints only
their names, never a value. Standard library only, so it runs before any install.
"""

import argparse
import base64
import os
import secrets
from collections.abc import Callable, Sequence
from pathlib import Path

ENVIRONMENTS = ("dev", "test", "prod")
DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "secrets"
DATABASE_ROLES = (
    "kanakku_migrator",
    "kanakku_api",
    "kanakku_ai",
    "kanakku_indexer",
    "kanakku_worker",
    "kanakku_dispatcher",
    "kanakku_backup",
)
DIRECTORY_MODE = 0o700
FILE_MODE = 0o600


def new_password() -> str:
    return secrets.token_urlsafe(32)


def new_app_key() -> str:
    """One key-ring line: version 1 and 32 random bytes in base64."""
    return "1:" + base64.b64encode(os.urandom(32)).decode("ascii")


SECRET_FILES: dict[str, Callable[[], str]] = {
    "pg_superuser_password": new_password,
    **{f"pg_{role}_password": new_password for role in DATABASE_ROLES},
    "app_encryption_key": new_app_key,
}


def create_secret_file(path: Path, value: str) -> bool:
    """Create path with mode 0600 holding value. Return False if it already exists."""
    try:
        # O_EXCL never opens an existing file and never follows a symlink at path.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    except FileExistsError:
        return False
    try:
        # The umask can only clear bits of FILE_MODE; set the mode exactly.
        os.fchmod(fd, FILE_MODE)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(value)
    except BaseException:
        path.unlink(missing_ok=True)  # never leave a partial secret behind
        raise
    return True


def setup_secrets(env_dir: Path) -> list[str]:
    """Create the missing secret files in env_dir. Return the names created."""
    env_dir.mkdir(mode=DIRECTORY_MODE, parents=True, exist_ok=True)
    env_dir.chmod(DIRECTORY_MODE)
    return [
        name
        for name, generate in SECRET_FILES.items()
        if create_secret_file(env_dir / name, generate())
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create the missing secret files for one environment."
    )
    parser.add_argument("--env", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)

    for name in setup_secrets(args.root / args.env):
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
