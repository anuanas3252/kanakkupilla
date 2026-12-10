"""Baseline: the module schemas, the maintenance flag, and the first grants.

Revision ID: 0001
Revises: none

- The 13 module schemas, owned by kanakku_migrator. PUBLIC has no privilege on any of
  them. kanakku_api uses identity, audit and ops; the other runtime roles use ops only.
- `ops.maintenance`: one row that holds the maintenance flag (ARCHITECTURE 12.4). It is
  not owned data, so it has no owner_id and no RLS. Every runtime role may read it;
  only the migrator changes it.
- Every runtime role may read `public.alembic_version`, for the readiness check.

The schema list is a frozen copy of `kanakku.platform.db.schema.SCHEMAS`: a migration
must not change when application code changes. Migrations are forward-only
(ARCHITECTURE 7.9), so there is no downgrade.
"""

from typing import Final

from alembic import op

revision: Final = "0001"
down_revision: Final = None
branch_labels: Final = None
depends_on: Final = None

UPGRADE: Final[tuple[str, ...]] = (
    "CREATE SCHEMA identity",
    "CREATE SCHEMA ledger",
    "CREATE SCHEMA currency",
    "CREATE SCHEMA imports",
    "CREATE SCHEMA planning",
    "CREATE SCHEMA debt",
    "CREATE SCHEMA reporting",
    "CREATE SCHEMA reporting_ai",
    "CREATE SCHEMA documents",
    "CREATE SCHEMA ai",
    "CREATE SCHEMA notify",
    "CREATE SCHEMA audit",
    "CREATE SCHEMA ops",
    """
    REVOKE ALL ON SCHEMA
      identity, ledger, currency, imports, planning, debt, reporting, reporting_ai,
      documents, ai, notify, audit, ops
    FROM PUBLIC
    """,
    "GRANT USAGE ON SCHEMA identity, audit, ops TO kanakku_api",
    """
    GRANT USAGE ON SCHEMA ops
    TO kanakku_ai, kanakku_indexer, kanakku_worker, kanakku_dispatcher
    """,
    """
    CREATE TABLE ops.maintenance (
      singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
      enabled boolean NOT NULL DEFAULT false,
      reason text,
      changed_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "INSERT INTO ops.maintenance DEFAULT VALUES",
    """
    GRANT SELECT ON ops.maintenance
    TO kanakku_api, kanakku_ai, kanakku_indexer, kanakku_worker, kanakku_dispatcher
    """,
    """
    GRANT SELECT ON public.alembic_version
    TO kanakku_api, kanakku_ai, kanakku_indexer, kanakku_worker, kanakku_dispatcher
    """,
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    message = "migrations are forward-only (ARCHITECTURE 7.9)"
    raise NotImplementedError(message)
