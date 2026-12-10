"""The maintenance flag and the migration head (ARCHITECTURE 12.4, 7.9).

`ops.maintenance` holds one row. Every runtime role reads it. Only the migrator writes
it, so `set_maintenance` fails with a privilege error for any other role. The CLI runs
it as the migrator.

`alembic_head` names the revision the code expects. The readiness check compares it
with the revision recorded in `public.alembic_version`.
"""

from dataclasses import dataclass
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text


@dataclass(frozen=True)
class MaintenanceState:
    enabled: bool
    reason: str | None


def maintenance_state(conn: Connection) -> MaintenanceState:
    """Read the flag. A missing row means maintenance is off, the column default."""
    row = conn.execute(
        text("SELECT enabled, reason FROM ops.maintenance")
    ).one_or_none()
    if row is None:
        return MaintenanceState(enabled=False, reason=None)
    return MaintenanceState(enabled=row.enabled, reason=row.reason)


def set_maintenance(conn: Connection, *, enabled: bool, reason: str | None) -> None:
    """Turn the flag on or off. The caller owns the transaction.

    It inserts the row when it is missing, so the call never silently does nothing.
    A role without INSERT and UPDATE on `ops.maintenance` gets SQLSTATE 42501.
    """
    conn.execute(
        text(
            """
            INSERT INTO ops.maintenance (singleton, enabled, reason, changed_at)
            VALUES (true, :enabled, :reason, now())
            ON CONFLICT (singleton) DO UPDATE
            SET enabled = excluded.enabled,
                reason = excluded.reason,
                changed_at = excluded.changed_at
            """
        ),
        {"enabled": enabled, "reason": reason},
    )


def alembic_head(alembic_dir: Path) -> str:
    """Return the head revision of the migrations in `alembic_dir`.

    It reads the revision files only: no alembic.ini and no database. More than one
    head raises alembic's `CommandError`, and a directory with no revision raises
    `RuntimeError`.
    """
    config = Config()
    # ConfigParser reads `%` as interpolation, so a literal one must be doubled.
    config.set_main_option("script_location", str(alembic_dir).replace("%", "%%"))
    head = ScriptDirectory.from_config(config).get_current_head()
    if head is None:
        message = f"no migration revision in {alembic_dir}"
        raise RuntimeError(message)
    return head
