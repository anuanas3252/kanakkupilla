"""Audit events: the append-only, owner-scoped audit trail (AUD-01, AUD-02).

Revision ID: 0002
Revises: 0001

- `audit.events` holds one row per audited action: who acted (`actor`), what was done
  (`action`, dotted lowercase names such as `auth.signin`), to what (`object_type`,
  `object_id`), how it ended (`result`), the `correlation_id` of the request, flat
  `details`, and `occurred_at`, which the database sets.
- Owner RLS, enabled and forced, through `apply_owner_rls`, the one source of the
  policy SQL (SR-02, ruling R-RLS).
- kanakku_api may INSERT and SELECT, nothing else. No runtime role may UPDATE, DELETE
  or TRUNCATE an event (AUD-02, SR-06); a grant change needs an ADR.
- The index on (owner_id, occurred_at DESC) serves an owner's newest-first audit list.

Migrations are forward-only (ARCHITECTURE 7.9), so there is no downgrade.
"""

from typing import Final

from alembic import op

from kanakku.platform.db.migration_helpers import apply_owner_rls

revision: Final = "0002"
down_revision: Final = "0001"
branch_labels: Final = None
depends_on: Final = None

TABLE: Final = "audit.events"

CREATE: Final[tuple[str, ...]] = (
    r"""
    CREATE TABLE audit.events (
      id uuid PRIMARY KEY,
      owner_id uuid NOT NULL,
      actor text NOT NULL CHECK (actor IN ('owner', 'system', 'cli')),
      action text NOT NULL CHECK (action ~ '^[a-z_]+(\.[a-z_]+)+$'),
      object_type text,
      object_id uuid,
      result text NOT NULL CHECK (result IN ('success', 'failure', 'denied')),
      correlation_id text,
      details jsonb NOT NULL DEFAULT '{}',
      occurred_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX events_owner_id_occurred_at_idx
    ON audit.events (owner_id, occurred_at DESC)
    """,
)

GRANTS: Final[tuple[str, ...]] = (
    "GRANT INSERT, SELECT ON audit.events TO kanakku_api",
)


def upgrade() -> None:
    for statement in CREATE:
        op.execute(statement)
    apply_owner_rls(op, TABLE)
    for statement in GRANTS:
        op.execute(statement)


def downgrade() -> None:
    message = "migrations are forward-only (ARCHITECTURE 7.9)"
    raise NotImplementedError(message)
