"""`alembic_head` reads the head revision from the migration files, with no database
and no alembic.ini."""

from pathlib import Path

import pytest
from alembic.util import CommandError

from kanakku.platform.db.maintenance import alembic_head

REPO_ALEMBIC = Path(__file__).resolve().parents[3] / "alembic"


def write_revision(alembic_dir: Path, revision: str, down_revision: str | None) -> None:
    versions = alembic_dir / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    (versions / f"{revision}_step.py").write_text(
        f'revision = "{revision}"\ndown_revision = {down_revision!r}\n',
        encoding="utf-8",
    )


def test_alembic_head_is_the_newest_revision(tmp_path):
    write_revision(tmp_path, "0001", None)
    write_revision(tmp_path, "0002", "0001")
    assert alembic_head(tmp_path) == "0002"


def test_alembic_head_reads_the_repository_migrations():
    head = alembic_head(REPO_ALEMBIC)
    assert list((REPO_ALEMBIC / "versions").glob(f"{head}_*.py"))


def test_alembic_head_accepts_a_percent_sign_in_the_path(tmp_path):
    # A raw `%` in a config value would be read as interpolation.
    path = tmp_path / "100%migrations"
    write_revision(path, "0001", None)
    assert alembic_head(path) == "0001"


def test_alembic_head_rejects_a_directory_without_revisions(tmp_path):
    (tmp_path / "versions").mkdir()
    with pytest.raises(RuntimeError, match="no migration"):
        alembic_head(tmp_path)


def test_alembic_head_rejects_two_heads(tmp_path):
    write_revision(tmp_path, "0001", None)
    write_revision(tmp_path, "0002a", "0001")
    write_revision(tmp_path, "0002b", "0001")
    with pytest.raises(CommandError):
        alembic_head(tmp_path)
