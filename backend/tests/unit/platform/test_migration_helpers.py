"""Unit tests for the owner RLS helper that migrations use (SR-02, ARCHITECTURE 7.8)."""

from unittest.mock import call, create_autospec

import pytest
from alembic.operations import Operations

from kanakku.platform.db.migration_helpers import (
    NON_OWNED_TABLES,
    OWNER_POLICY,
    apply_owner_rls,
    owner_rls_statements,
)

# Controller ruling (Task 10/11): NULLIF turns an empty setting into NULL, so a session
# that set the owner in an earlier transaction sees no rows instead of a cast error.
OWNER_ID_PREDICATE = (
    "owner_id = NULLIF(current_setting('app.owner_id', true), '')::uuid"
)
ID_PREDICATE = "id = NULLIF(current_setting('app.owner_id', true), '')::uuid"


def test_owner_rls_statements_force_rls_and_policy():
    sql = owner_rls_statements("ops.rls_probe")
    assert sql[1] == "ALTER TABLE ops.rls_probe FORCE ROW LEVEL SECURITY"
    assert (
        "owner_id = NULLIF(current_setting('app.owner_id', true), '')::uuid" in sql[2]
    )


def test_owner_rls_statements_are_enable_force_then_policy():
    assert owner_rls_statements("ledger.accounts") == [
        "ALTER TABLE ledger.accounts ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE ledger.accounts FORCE ROW LEVEL SECURITY",
        "CREATE POLICY owner_isolation ON ledger.accounts"
        f" USING ({OWNER_ID_PREDICATE}) WITH CHECK ({OWNER_ID_PREDICATE})",
    ]


def test_owner_rls_statements_on_id_column():
    sql = owner_rls_statements("identity.owners", owner_column="id")
    assert sql[2] == (
        "CREATE POLICY owner_isolation ON identity.owners"
        f" USING ({ID_PREDICATE}) WITH CHECK ({ID_PREDICATE})"
    )


def test_policy_name_is_owner_isolation():
    assert OWNER_POLICY == "owner_isolation"
    assert f"CREATE POLICY {OWNER_POLICY} ON " in owner_rls_statements("ops.x")[2]


def test_only_the_maintenance_flag_and_signin_log_are_not_owned():
    # identity.signin_attempts counts failed sign-ins whatever login was typed, before
    # any owner is known, so it has no owner column (Task 15).
    assert (
        frozenset({"ops.maintenance", "identity.signin_attempts"}) == NON_OWNED_TABLES
    )


def test_owner_rls_statements_reject_bad_identifier():
    with pytest.raises(ValueError):
        owner_rls_statements("ops.probe; drop table x")


@pytest.mark.parametrize(
    "table",
    [
        "",
        "probe",
        "ops.",
        ".probe",
        "ops.probe.extra",
        "Ops.probe",
        "ops.Probe",
        "ops.probe1",
        "ops.pro be",
        '"ops".probe',
        "ops.probe--",
        # `$` in a regex also matches before a final newline; the helper must not.
        "ops.probe\n",
        "\nops.probe",
        "ops.probeé",
    ],
)
def test_owner_rls_statements_reject_table_outside_the_pattern(table):
    with pytest.raises(ValueError, match=r"schema\.table"):
        owner_rls_statements(table)


@pytest.mark.parametrize("column", ["owner", "owner_id; drop table x", "ID", ""])
def test_owner_rls_statements_reject_other_owner_column(column):
    # The Literal type does not bind at runtime; the column goes into SQL text.
    with pytest.raises(ValueError, match="owner column"):
        owner_rls_statements("ops.probe", owner_column=column)


def test_apply_owner_rls_executes_each_statement_in_order():
    op = create_autospec(Operations, instance=True)
    apply_owner_rls(op, "audit.events")
    assert op.execute.call_args_list == [
        call(statement) for statement in owner_rls_statements("audit.events")
    ]


def test_apply_owner_rls_passes_the_owner_column():
    op = create_autospec(Operations, instance=True)
    apply_owner_rls(op, "identity.owners", owner_column="id")
    assert op.execute.call_args_list == [
        call(statement)
        for statement in owner_rls_statements("identity.owners", owner_column="id")
    ]


def test_apply_owner_rls_validates_before_executing():
    op = create_autospec(Operations, instance=True)
    with pytest.raises(ValueError):
        apply_owner_rls(op, "ops.probe; drop table x")
    op.execute.assert_not_called()
