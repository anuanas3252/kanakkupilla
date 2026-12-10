"""The maintenance flag in `ops.maintenance`: every runtime role reads it, only the
migrator writes it (migration 0001, ARCHITECTURE 12.4)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from kanakku.platform.db import maintenance
from kanakku.platform.db.maintenance import MaintenanceState
from tests.integration.harness import sqlstate_of

INSUFFICIENT_PRIVILEGE = "42501"
OFF = MaintenanceState(enabled=False, reason=None)


def count_rows(conn) -> int:
    return int(conn.scalar(text("SELECT count(*) FROM ops.maintenance")))


def test_maintenance_is_off_after_migration(api_engine):
    with api_engine.connect() as conn:
        assert maintenance.maintenance_state(conn) == OFF


def test_migrator_turns_maintenance_on_and_off(migrator_engine, api_engine):
    with migrator_engine.begin() as conn:
        maintenance.set_maintenance(conn, enabled=True, reason="restoring a backup")
    with api_engine.connect() as conn:
        assert maintenance.maintenance_state(conn) == MaintenanceState(
            enabled=True, reason="restoring a backup"
        )

    with migrator_engine.begin() as conn:
        maintenance.set_maintenance(conn, enabled=False, reason=None)
    with api_engine.connect() as conn:
        assert maintenance.maintenance_state(conn) == OFF


def test_set_maintenance_keeps_a_single_row(migrator_engine):
    with migrator_engine.begin() as conn:
        maintenance.set_maintenance(conn, enabled=True, reason="one")
        maintenance.set_maintenance(conn, enabled=True, reason="two")
        assert count_rows(conn) == 1
        assert maintenance.maintenance_state(conn).reason == "two"


def test_set_maintenance_restores_a_missing_row(migrator_engine):
    with migrator_engine.begin() as conn:
        conn.execute(text("DELETE FROM ops.maintenance"))
        assert maintenance.maintenance_state(conn) == OFF
        maintenance.set_maintenance(conn, enabled=True, reason="rebuilt")
        assert count_rows(conn) == 1
        assert maintenance.maintenance_state(conn).enabled is True


def test_api_role_cannot_change_maintenance(api_engine, migrator_engine):
    with pytest.raises(ProgrammingError) as error, api_engine.begin() as conn:
        maintenance.set_maintenance(conn, enabled=True, reason="not allowed")
    assert sqlstate_of(error.value) == INSUFFICIENT_PRIVILEGE

    with migrator_engine.connect() as conn:
        assert maintenance.maintenance_state(conn) == OFF
