"""The database schemas and runtime roles (Global Constraints, Database and Roles).

Migration 0001 creates the schemas from its own frozen copy of this list, because a
migration must not change when application code changes. The integration tests check
that the two agree.
"""

from typing import Final

SCHEMAS: Final[tuple[str, ...]] = (
    "identity",
    "ledger",
    "currency",
    "imports",
    "planning",
    "debt",
    "reporting",
    "reporting_ai",
    "documents",
    "ai",
    "notify",
    "audit",
    "ops",
)

# The roles the processes connect as. None is a superuser, bypasses RLS, or owns an
# object (SR-09). kanakku_migrator and kanakku_backup are not runtime roles.
RUNTIME_ROLES: Final[tuple[str, ...]] = (
    "kanakku_api",
    "kanakku_ai",
    "kanakku_indexer",
    "kanakku_worker",
    "kanakku_dispatcher",
)
