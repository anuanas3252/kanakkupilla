"""Owner row-level security for migrations (SR-02, AD-02, ARCHITECTURE 7.8).

A migration that creates an owned table calls `apply_owner_rls(op, "<schema>.<table>")`
in the same migration. That enables and forces row-level security on the table and
creates the `owner_isolation` policy, which shows and accepts only the rows of the owner
in `app.owner_id`. The unit of work sets that value from a `Principal` (SR-01).

The policy fails closed. In a session that never set the value,
`current_setting(..., true)` is NULL. In a pooled session that set it locally in an
earlier transaction, it is ''. NULLIF turns '' into NULL too, so without a principal the
predicate is `<col> = NULL`, which is never true: no row is visible or changed, and an
insert fails the WITH CHECK. Without NULLIF, '' would raise on the uuid cast (controller
ruling, Tasks 10 and 11).

The integration guard `find_tables_without_forced_rls` fails on any table in the module
schemas that lacks this, except the tables in `NON_OWNED_TABLES`.
"""

import re
from typing import Final, Literal

from alembic.operations import Operations

OWNER_POLICY: Final = "owner_isolation"

# Tables in the module schemas that hold no owner data, so they have no owner column and
# no RLS. Add a table in the same change as the migration that creates it, with a line
# below that says why.
# - ops.maintenance: the one maintenance flag for the whole system.
# - identity.signin_attempts: the sign-in log that the throttle counts. It records
#   every attempt, whatever login was typed and before any owner is known, so it has
#   no owner. It stores a hash of the typed login, never the text, and no runtime role
#   has a grant on it; only the identity definer functions read and write it.
NON_OWNED_TABLES: Final[frozenset[str]] = frozenset(
    {"ops.maintenance", "identity.signin_attempts"}
)

type OwnerColumn = Literal["owner_id", "id"]

# Both identifiers go into SQL text, so each is checked against an allowlist (SR-07).
# The table name comes from migration code. The check uses fullmatch, because `$` would
# also match before a final newline.
_TABLE: Final = re.compile(r"[a-z_]+\.[a-z_]+")
_OWNER_COLUMNS: Final[frozenset[str]] = frozenset({"owner_id", "id"})


def owner_rls_statements(
    table: str, *, owner_column: OwnerColumn = "owner_id"
) -> list[str]:
    """The statements that put `table` under owner RLS: enable, force, then the policy.

    `table` must be `<schema>.<table>` in lowercase letters and underscores.
    `owner_column` is `id` only for `identity.owners`, whose key is the owner id.
    """
    if _TABLE.fullmatch(table) is None:
        message = f"table must be schema.table in lowercase letters and _: {table!r}"
        raise ValueError(message)
    if owner_column not in _OWNER_COLUMNS:
        message = f"owner column must be owner_id or id: {owner_column!r}"
        raise ValueError(message)
    predicate = (
        f"{owner_column} = NULLIF(current_setting('app.owner_id', true), '')::uuid"
    )
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY {OWNER_POLICY} ON {table}"
        f" USING ({predicate}) WITH CHECK ({predicate})",
    ]


def apply_owner_rls(
    op: Operations, table: str, *, owner_column: OwnerColumn = "owner_id"
) -> None:
    """Run `owner_rls_statements` in the current migration.

    The arguments are checked before the first statement runs.
    """
    for statement in owner_rls_statements(table, owner_column=owner_column):
        op.execute(statement)
