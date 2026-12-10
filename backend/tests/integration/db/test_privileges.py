"""The table privilege matrix of the runtime roles (SR-06, SR-09, ARCHITECTURE 11.4)."""

import pytest
from sqlalchemy import text

from kanakku.platform.db.schema import RUNTIME_ROLES
from tests.integration.db.privileges import EXPECTED_PRIVILEGES

TABLE_PRIVILEGES = {
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
}


@pytest.mark.parametrize(("role", "table", "privilege", "allowed"), EXPECTED_PRIVILEGES)
def test_privilege_matrix(migrator_engine, role, table, privilege, allowed):
    with migrator_engine.connect() as c:
        assert (
            c.scalar(
                text("select has_table_privilege(:r, :t, :p)"),
                {"r": role, "t": table, "p": privilege},
            )
            is allowed
        )


def test_privilege_matrix_rows_are_well_formed():
    assert EXPECTED_PRIVILEGES
    for role, _table, privilege, allowed in EXPECTED_PRIVILEGES:
        assert role in RUNTIME_ROLES
        assert privilege in TABLE_PRIVILEGES
        assert isinstance(allowed, bool)
    keys = [row[:3] for row in EXPECTED_PRIVILEGES]
    assert len(keys) == len(set(keys)), "a (role, table, privilege) row repeats"
