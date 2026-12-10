"""Create the secret files for one environment under infra/secrets/<env>/.

Usage: python3 infra/scripts/setup_secrets.py --env {dev,test,prod} [--root DIR]

The directory is mode 0700 and every file is mode 0640 (ruling T30, which changes the
0600 of ARCHITECTURE 11.5). Compose mounts a file secret into a container with its host
owner and mode, and on a native Docker Engine the container user, not the host user,
reads it. So the files are readable by their group: the api and migrate containers
join it (compose `group_add: [${KANAKKU_SECRETS_GID}]`), and postgres copies them as
root before it drops to the postgres user. No other host user can reach the files,
because the directory is 0700.

The script never overwrites a file: it creates only the missing ones and prints only
their names, never a value. It does set the mode of the existing files, so secrets
made by an earlier version (mode 0600) become readable to the containers. It refuses
a symbolic link in place of the directory or of a file. Standard library only, so it
runs before any install.
"""

import argparse
import base64
import errno
import os
import secrets
import stat
import sys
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
FILE_MODE = 0o640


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


class SetupError(Exception):
    """A path in the secrets directory is not safe to write to."""


def create_secret_file(path: Path, value: str) -> bool:
    """Create path with mode 0640 holding value. Return False if it already exists."""
    try:
        # O_EXCL never opens an existing file and never follows a symlink at path.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    except FileExistsError:
        return False
    try:
        # The umask can only clear bits of FILE_MODE; set the mode exactly.
        os.fchmod(fd, FILE_MODE)
        data = value.encode("ascii")
        while data:
            data = data[os.write(fd, data) :]
    except BaseException:
        path.unlink(missing_ok=True)  # never leave a partial secret behind
        raise
    finally:
        os.close(fd)
    return True


def set_secret_mode(path: Path) -> None:
    """Set mode 0640 on an existing secret file, never through a symbolic link."""
    try:
        # O_NONBLOCK: a FIFO in place of the file must not hang the script.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        if error.errno == errno.ELOOP:
            message = f"{path} is a symbolic link; replace it with the file"
            raise SetupError(message) from error
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            message = f"{path} is not a regular file"
            raise SetupError(message)
        os.fchmod(fd, FILE_MODE)
    finally:
        os.close(fd)


def setup_secrets(env_dir: Path) -> list[str]:
    """Create the missing secret files in env_dir. Return the names created."""
    if env_dir.is_symlink():
        message = f"{env_dir} is a symbolic link; use a directory"
        raise SetupError(message)
    env_dir.mkdir(mode=DIRECTORY_MODE, parents=True, exist_ok=True)
    env_dir.chmod(DIRECTORY_MODE)
    created: list[str] = []
    for name, generate in SECRET_FILES.items():
        path = env_dir / name
        if create_secret_file(path, generate()):
            created.append(name)
        else:
            set_secret_mode(path)
    return created


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create the missing secret files for one environment."
    )
    parser.add_argument("--env", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)

    try:
        created = setup_secrets(args.root / args.env)
    except SetupError as error:
        print(f"setup_secrets: {error}", file=sys.stderr)
        return 1
    for name in created:
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
