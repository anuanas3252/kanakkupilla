"""Catalog guards for the database rules (SR-02, SR-08, SR-09), and for views.

Each guard reads the system catalogs through the connection it is given and returns a
sorted list of findings. An empty list means the rule holds. The guards only read, so
any role may run them.

They cover every table and function in the module schemas (`SCHEMAS`) and the seven
roles of the Global Constraints, so a later migration is checked by the same tests with
no change here. A role that the guards look for and do not find is a finding too, so a
renamed role cannot make a guard pass on an empty set.
"""

import re
from collections.abc import Mapping
from typing import Final

from sqlalchemy import Connection, text

from kanakku.platform.db.migration_helpers import NON_OWNED_TABLES, OWNER_POLICY
from kanakku.platform.db.schema import RUNTIME_ROLES, SCHEMAS
from tests.integration.harness import BACKUP, LOGIN_ROLES, MIGRATOR

# The seven roles of the Global Constraints: the migrator, the runtime roles, backup.
GUARDED_ROLES: Final[tuple[str, ...]] = LOGIN_ROLES
# Only these two bypass RLS. Migrations and pg_dump need it (ARCHITECTURE 7.8).
BYPASSRLS_ROLES: Final = frozenset({MIGRATOR, BACKUP})
# kanakku_backup reads everything through pg_read_all_data. No other role is a member
# of any role.
ALLOWED_MEMBERSHIPS: Final[Mapping[str, frozenset[str]]] = {
    BACKUP: frozenset({"pg_read_all_data"}),
}
# statement_timeout is the only role setting (Global Constraints, Roles). A setting that
# a superuser puts on a role applies at login even if it is superuser-only, for example
# session_replication_role = replica, which turns off triggers.
ALLOWED_ROLE_SETTINGS: Final = frozenset({"statement_timeout"})
# The roles that own no object (SR-09) and hold no grant that RLS does not filter: the
# runtime roles, and kanakku_backup, which only reads.
RESTRICTED_ROLES: Final[tuple[str, ...]] = (*RUNTIME_ROLES, BACKUP)
# Table privileges that RLS does not filter. TRUNCATE empties the rows of every owner.
# TRIGGER attaches code, and REFERENCES a foreign key, to a table the role cannot read.
RLS_BYPASSING_PRIVILEGES: Final = ("TRUNCATE", "REFERENCES", "TRIGGER")

# The views and materialized views that a review has cleared, by qualified name. A view
# has no RLS of its own. A plain view reads its tables with its owner's rights, and the
# migrator has BYPASSRLS, so a migrator-owned view shows every owner's rows. A
# materialized view stores the rows of every owner. An entry needs an ADR that settles
# the view's owner, security_invoker, and an explicit owner predicate (ARCHITECTURE
# 7.8, once corrected). Until then every view is a finding.
ALLOWED_VIEWS: frozenset[str] = frozenset()

# The owner_rls_statements predicate as pg_get_expr prints it. The form without NULLIF
# is a finding: it raises on the '' that a reused pooled session holds.
_OWNER_PREDICATES: Final = [
    f"({column} = (NULLIF(current_setting('app.owner_id'::text, true),"
    " ''::text))::uuid)"
    for column in ("owner_id", "id")
]
# The last schema of a search_path setting is pg_temp. A quoted name ends in `"`.
_ENDS_WITH_PG_TEMP: Final = re.compile(r"(?:\A|,)\s*pg_temp\s*\Z")

_TABLES_WITHOUT_OWNER_RLS: Final = text(
    """
    SELECT format('%s.%s', n.nspname, c.relname) AS name
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY (CAST(:schemas AS text[]))
      AND c.relkind IN ('r', 'p')
      AND NOT (
        c.relrowsecurity
        AND c.relforcerowsecurity
        AND EXISTS (
          SELECT FROM pg_catalog.pg_policy AS p
          WHERE p.polrelid = c.oid
            AND p.polname = :policy
            AND p.polpermissive
            AND p.polcmd = '*'
            AND p.polroles = '{0}'::oid[]
            AND pg_catalog.pg_get_expr(p.polqual, p.polrelid)
              = ANY (CAST(:predicates AS text[]))
            AND pg_catalog.pg_get_expr(p.polwithcheck, p.polrelid)
              = pg_catalog.pg_get_expr(p.polqual, p.polrelid)
        )
        AND NOT EXISTS (
          SELECT FROM pg_catalog.pg_policy AS p
          WHERE p.polrelid = c.oid AND p.polpermissive AND p.polname <> :policy
        )
      )
    """
)

_OWNER_COLUMN_TABLES: Final = text(
    """
    SELECT format('%s.%s', n.nspname, c.relname)
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    JOIN pg_catalog.pg_attribute AS a ON a.attrelid = c.oid
    WHERE format('%s.%s', n.nspname, c.relname) = ANY (CAST(:tables AS text[]))
      AND a.attname = 'owner_id'
      AND a.attnum > 0
      AND NOT a.attisdropped
    """
)

_VIEWS: Final = text(
    """
    SELECT format('%s.%s', n.nspname, c.relname),
      CASE c.relkind WHEN 'v' THEN 'view' ELSE 'materialized view' END
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY (CAST(:schemas AS text[]))
      AND c.relkind IN ('v', 'm')
    """
)

_ROLES: Final = text(
    """
    SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
    FROM pg_catalog.pg_roles
    WHERE rolname = ANY (CAST(:roles AS text[]))
    """
)

_MEMBERSHIPS: Final = text(
    """
    SELECT m.rolname, g.rolname
    FROM pg_catalog.pg_auth_members AS a
    JOIN pg_catalog.pg_roles AS m ON m.oid = a.member
    JOIN pg_catalog.pg_roles AS g ON g.oid = a.roleid
    WHERE m.rolname = ANY (CAST(:roles AS text[]))
    """
)

# Settings for the role in every database, not only the ones in pg_roles.rolconfig.
_ROLE_SETTINGS: Final = text(
    """
    SELECT r.rolname, split_part(s.setting, '=', 1)
    FROM pg_catalog.pg_db_role_setting AS d
    JOIN pg_catalog.pg_roles AS r ON r.oid = d.setrole
    CROSS JOIN LATERAL unnest(d.setconfig) AS s (setting)
    WHERE r.rolname = ANY (CAST(:roles AS text[]))
    """
)

# pg_shdepend records the owner of every object in every database of the cluster, and
# of the shared objects (dbid 0). pg_describe_object can name only those of the current
# database and the shared ones.
_OWNED_OBJECTS: Final = text(
    """
    SELECT r.rolname,
      CASE
        WHEN d.dbid = 0 OR db.datname = pg_catalog.current_database()
          THEN pg_catalog.pg_describe_object(d.classid, d.objid, d.objsubid)
        ELSE format('%s %s in database %s', d.classid::regclass, d.objid, db.datname)
      END
    FROM pg_catalog.pg_shdepend AS d
    JOIN pg_catalog.pg_roles AS r ON r.oid = d.refobjid
    LEFT JOIN pg_catalog.pg_database AS db ON db.oid = d.dbid
    WHERE d.refclassid = 'pg_catalog.pg_authid'::regclass
      AND d.deptype = 'o'
      AND r.rolname = ANY (CAST(:roles AS text[]))
    """
)

_DEFINER_FUNCTIONS: Final = text(
    """
    SELECT
      format(
        '%s.%s(%s)',
        n.nspname, p.proname, pg_catalog.pg_get_function_identity_arguments(p.oid)
      ),
      pg_catalog.pg_get_userbyid(p.proowner),
      p.proconfig,
      pg_catalog.has_function_privilege('public', p.oid, 'EXECUTE')
    FROM pg_catalog.pg_proc AS p
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
    WHERE n.nspname = ANY (CAST(:schemas AS text[]))
      AND p.prosecdef
    """
)

# A column-level REFERENCES grant counts too, so REFERENCES uses the any-column check.
_RLS_BYPASSING_GRANTS: Final = text(
    """
    SELECT g.role, format('%s.%s', n.nspname, c.relname), v.privilege
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    CROSS JOIN unnest(CAST(:roles AS text[])) AS g (role)
    CROSS JOIN unnest(CAST(:privileges AS text[])) AS v (privilege)
    WHERE n.nspname = ANY (CAST(:schemas AS text[]))
      AND c.relkind IN ('r', 'p')
      AND CASE v.privilege
        WHEN 'REFERENCES'
          THEN pg_catalog.has_any_column_privilege(
            CAST(g.role AS name), c.oid, v.privilege
          )
        ELSE pg_catalog.has_table_privilege(CAST(g.role AS name), c.oid, v.privilege)
      END
    """
)


def _missing_roles(conn: Connection, roles: tuple[str, ...]) -> list[str]:
    found = {row[0] for row in conn.execute(_ROLES, {"roles": list(roles)})}
    return [f"{role}: missing" for role in roles if role not in found]


def find_tables_without_forced_rls(conn: Connection) -> list[str]:
    """Tables in the module schemas that are not under owner RLS (SR-02).

    A table passes only if RLS is enabled and forced, it has the `owner_isolation`
    policy exactly as `owner_rls_statements` creates it (permissive, for every command
    and role, the same owner predicate for USING and WITH CHECK), and no other
    permissive policy widens it. Partitions are checked on their own, because a query
    that names a partition does not use the policies of its parent. The tables in
    `NON_OWNED_TABLES` are skipped.
    """
    params = {
        "schemas": list(SCHEMAS),
        "policy": OWNER_POLICY,
        "predicates": _OWNER_PREDICATES,
    }
    names = conn.scalars(_TABLES_WITHOUT_OWNER_RLS, params)
    return sorted(name for name in names if name not in NON_OWNED_TABLES)


def find_owned_tables_marked_non_owned(conn: Connection) -> list[str]:
    """Tables in `NON_OWNED_TABLES` that have an `owner_id` column.

    Listing a table there silences `find_tables_without_forced_rls`, so an owned table
    must never be listed.
    """
    tables = sorted(NON_OWNED_TABLES)
    return sorted(conn.scalars(_OWNER_COLUMN_TABLES, {"tables": tables}))


def find_unreviewed_views(conn: Connection) -> list[str]:
    """Views and materialized views in the module schemas not in `ALLOWED_VIEWS`.

    This fails closed: a migration that adds a view fails the guard test until the
    view is cleared and added to `ALLOWED_VIEWS`.
    """
    rows = conn.execute(_VIEWS, {"schemas": list(SCHEMAS)})
    return sorted(f"{name}: {kind}" for name, kind in rows if name not in ALLOWED_VIEWS)


def find_dangerous_role_attributes(conn: Connection) -> list[str]:
    """Dangerous attributes, memberships and settings of the seven roles (SR-09).

    No role is a superuser or has CREATEDB, CREATEROLE or REPLICATION. Only the
    migrator and kanakku_backup have BYPASSRLS. Only kanakku_backup is a member of a
    role, pg_read_all_data. No role has a setting other than statement_timeout.
    """
    params = {"roles": list(GUARDED_ROLES)}
    findings = set(_missing_roles(conn, GUARDED_ROLES))
    for name, superuser, createdb, createrole, replication, bypassrls in conn.execute(
        _ROLES, params
    ):
        attributes = {
            "SUPERUSER": superuser,
            "CREATEDB": createdb,
            "CREATEROLE": createrole,
            "REPLICATION": replication,
            "BYPASSRLS": bypassrls and name not in BYPASSRLS_ROLES,
        }
        findings.update(f"{name}: {key}" for key, value in attributes.items() if value)
    for member, group in conn.execute(_MEMBERSHIPS, params):
        if group not in ALLOWED_MEMBERSHIPS.get(member, frozenset()):
            findings.add(f"{member}: member of {group}")
    for name, setting in conn.execute(_ROLE_SETTINGS, params):
        if setting not in ALLOWED_ROLE_SETTINGS:
            findings.add(f"{name}: sets {setting}")
    return sorted(findings)


def find_objects_owned_by_runtime_roles(conn: Connection) -> list[str]:
    """Objects in the cluster owned by a runtime role or kanakku_backup (SR-09).

    This covers every kind of object, in every database, including large objects,
    which a runtime role can create without any grant.
    """
    findings = _missing_roles(conn, RESTRICTED_ROLES)
    rows = conn.execute(_OWNED_OBJECTS, {"roles": list(RESTRICTED_ROLES)})
    findings.extend(f"{role} owns {description}" for role, description in rows)
    return sorted(findings)


def find_unsafe_definer_functions(conn: Connection) -> list[str]:
    """SECURITY DEFINER functions and procedures in the module schemas that break SR-08.

    Each must be owned by kanakku_migrator, set search_path with pg_temp last (else
    the temporary schema is searched first for tables), and not be executable by
    PUBLIC. A function gets one finding per broken rule.
    """
    findings: list[str] = []
    rows = conn.execute(_DEFINER_FUNCTIONS, {"schemas": list(SCHEMAS)})
    for signature, owner, config, public_execute in rows:
        if owner != MIGRATOR:
            findings.append(f"{signature}: owned by {owner}")
        search_paths = [
            entry.removeprefix("search_path=")
            for entry in config or []
            if entry.startswith("search_path=")
        ]
        if not search_paths:
            findings.append(f"{signature}: no search_path")
        elif not _ENDS_WITH_PG_TEMP.search(search_paths[-1]):
            findings.append(f"{signature}: search_path does not end with pg_temp")
        if public_execute:
            findings.append(f"{signature}: executable by PUBLIC")
    return sorted(findings)


def find_rls_bypassing_grants(conn: Connection) -> list[str]:
    """TRUNCATE, REFERENCES or TRIGGER on a module table for a restricted role.

    RLS filters SELECT, INSERT, UPDATE and DELETE only, so these privileges would
    reach the rows of every owner.
    """
    params = {
        "roles": list(RESTRICTED_ROLES),
        "privileges": list(RLS_BYPASSING_PRIVILEGES),
        "schemas": list(SCHEMAS),
    }
    rows = conn.execute(_RLS_BYPASSING_GRANTS, params)
    return sorted(f"{role}: {privilege} on {table}" for role, table, privilege in rows)
