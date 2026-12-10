"""The database guards: forced RLS, role attributes, object ownership, definer
functions, grants that RLS does not cover, and views (SR-02, SR-08, SR-09).

Each guard has a test that runs it on the migrated schema, where it must find nothing;
that covers every owned table and definer function the migrations create (audit and
identity so far). A clean schema cannot show that a guard fires, so each guard also has
probe tests: they create the defect in a transaction that rolls back and show that the
guard reports it. Probes that only a superuser can create use `admin_probe`.
"""

import pytest
from sqlalchemy import Connection, text

from kanakku.platform.db.migration_helpers import NON_OWNED_TABLES, owner_rls_statements
from kanakku.platform.db.schema import RUNTIME_ROLES, SCHEMAS
from tests.integration.db import guards
from tests.integration.db.guards import (
    GUARDED_ROLES,
    RESTRICTED_ROLES,
    find_dangerous_role_attributes,
    find_objects_owned_by_runtime_roles,
    find_owned_tables_marked_non_owned,
    find_rls_bypassing_grants,
    find_tables_without_forced_rls,
    find_unreviewed_views,
    find_unsafe_definer_functions,
)
from tests.integration.harness import BACKUP, MIGRATOR, SUPERUSER, admin_probe

# The seven roles of the Global Constraints, written out so that a shorter role list in
# code cannot shrink what the guards scan.
SEVEN_ROLES = {
    "kanakku_migrator",
    "kanakku_api",
    "kanakku_ai",
    "kanakku_indexer",
    "kanakku_worker",
    "kanakku_dispatcher",
    "kanakku_backup",
}
PREDICATE = "owner_id = NULLIF(current_setting('app.owner_id', true), '')::uuid"
# The policy text before the controller ruling: an empty setting raises 22P02.
OLD_PREDICATE = "owner_id = current_setting('app.owner_id', true)::uuid"
SAFE_SEARCH_PATH = "SET search_path = pg_catalog, pg_temp"


def _run(c: Connection, *statements: str) -> None:
    for statement in statements:
        c.execute(text(statement))


# --- Forced RLS on owned tables (SR-02) ---


def test_guard_reports_table_without_forced_rls(migrator_engine):
    with migrator_engine.connect() as c:
        c.execute(text("create table ledger.guard_probe (owner_id uuid)"))
        assert "ledger.guard_probe" in find_tables_without_forced_rls(c)
        c.rollback()


def test_schema_has_no_table_without_forced_rls(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_tables_without_forced_rls(c) == []


@pytest.mark.parametrize("schema", SCHEMAS)
def test_guard_checks_every_module_schema(migrator_engine, schema):
    table = f"{schema}.guard_probe"
    with migrator_engine.connect() as c:
        c.execute(text(f"create table {table} (owner_id uuid)"))
        found = find_tables_without_forced_rls(c)
        c.rollback()
    assert found == [table]


DEFECTS = {
    "rls_off": [],
    "not_forced": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        f"CREATE POLICY owner_isolation ON {{t}} USING ({PREDICATE})"
        f" WITH CHECK ({PREDICATE})",
    ],
    "forced_without_policy": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
    ],
    "policy_shows_every_row": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        "CREATE POLICY owner_isolation ON {t} USING (true) WITH CHECK (true)",
    ],
    "policy_reads_another_setting": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        "CREATE POLICY owner_isolation ON {t}"
        " USING (owner_id = NULLIF(current_setting('app.other', true), '')::uuid)"
        " WITH CHECK (owner_id = NULLIF(current_setting('app.other', true), '')::uuid)",
    ],
    "policy_without_nullif": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY owner_isolation ON {{t}} USING ({OLD_PREDICATE})"
        f" WITH CHECK ({OLD_PREDICATE})",
    ],
    "policy_checks_nothing_on_write": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY owner_isolation ON {{t}} USING ({PREDICATE}) WITH CHECK (true)",
    ],
    "policy_for_select_only": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY owner_isolation ON {{t}} FOR SELECT USING ({PREDICATE})",
    ],
    "policy_for_one_role": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY owner_isolation ON {{t}} TO kanakku_api USING ({PREDICATE})"
        f" WITH CHECK ({PREDICATE})",
    ],
    "policy_under_another_name": [
        "ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY isolation ON {{t}} USING ({PREDICATE})"
        f" WITH CHECK ({PREDICATE})",
    ],
    "extra_permissive_policy": [
        *owner_rls_statements("ledger.guard_probe"),
        "CREATE POLICY open_read ON {t} FOR SELECT USING (true)",
    ],
}


@pytest.mark.parametrize("statements", DEFECTS.values(), ids=DEFECTS.keys())
def test_guard_reports_table_with_rls_defect(migrator_engine, statements):
    table = "ledger.guard_probe"
    with migrator_engine.connect() as c:
        c.execute(text(f"create table {table} (owner_id uuid)"))
        _run(c, *(s.format(t=table) for s in statements))
        found = find_tables_without_forced_rls(c)
        c.rollback()
    assert found == [table]


ACCEPTED = {
    "owner_id": owner_rls_statements("ledger.guard_probe"),
    "id": owner_rls_statements("ledger.guard_probe", owner_column="id"),
    "extra_restrictive_policy": [
        *owner_rls_statements("ledger.guard_probe"),
        "CREATE POLICY named ON ledger.guard_probe AS RESTRICTIVE"
        " USING (owner_id IS NOT NULL)",
    ],
}


@pytest.mark.parametrize("statements", ACCEPTED.values(), ids=ACCEPTED.keys())
def test_guard_accepts_table_under_owner_rls(migrator_engine, statements):
    with migrator_engine.connect() as c:
        c.execute(text("create table ledger.guard_probe (id uuid, owner_id uuid)"))
        _run(c, *statements)
        found = find_tables_without_forced_rls(c)
        c.rollback()
    assert found == []


def test_guard_checks_each_partition(migrator_engine):
    with migrator_engine.connect() as c:
        c.execute(
            text(
                "create table ledger.guard_parent (owner_id uuid, k int)"
                " partition by list (k)"
            )
        )
        _run(c, *owner_rls_statements("ledger.guard_parent"))
        c.execute(
            text(
                "create table ledger.guard_part"
                " partition of ledger.guard_parent for values in (1)"
            )
        )
        found = find_tables_without_forced_rls(c)
        c.rollback()
    assert found == ["ledger.guard_part"]


def test_non_owned_tables_exist_and_are_skipped(migrator_engine):
    with migrator_engine.connect() as c:
        for table in NON_OWNED_TABLES:
            assert c.scalar(text("select to_regclass(:t)"), {"t": table}) is not None
            assert table not in find_tables_without_forced_rls(c)


def test_no_non_owned_table_has_an_owner_column(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_owned_tables_marked_non_owned(c) == []


def test_guard_reports_owned_table_marked_non_owned(migrator_engine, monkeypatch):
    # Listing an owned table in NON_OWNED_TABLES silences the forced-RLS guard, so
    # this guard reports it.
    marked = NON_OWNED_TABLES | {"ops.non_owned_probe"}
    monkeypatch.setattr(guards, "NON_OWNED_TABLES", marked)
    with migrator_engine.connect() as c:
        c.execute(text("create table ops.non_owned_probe (owner_id uuid)"))
        assert "ops.non_owned_probe" not in find_tables_without_forced_rls(c)
        found = find_owned_tables_marked_non_owned(c)
        c.rollback()
    assert found == ["ops.non_owned_probe"]


# --- Role attributes (SR-09) ---


def test_guard_scans_the_seven_roles():
    assert set(GUARDED_ROLES) == SEVEN_ROLES
    assert len(GUARDED_ROLES) == len(SEVEN_ROLES)


def test_runtime_roles_have_no_dangerous_attributes(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_dangerous_role_attributes(c) == []


@pytest.mark.parametrize("role", sorted(SEVEN_ROLES))
def test_guard_reports_each_dangerous_attribute(pg_admin_url, worker_db, role):
    attributes = ["SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION"]
    if role in RUNTIME_ROLES:
        attributes.append("BYPASSRLS")
    with admin_probe(pg_admin_url, worker_db) as c:
        _run(
            c,
            f"ALTER ROLE {role} {' '.join(attributes)}",
            f"GRANT pg_write_all_data TO {role}",
            # A superuser-set role setting applies at login, even a superuser-only one.
            f"ALTER ROLE {role} SET session_replication_role = replica",
        )
        found = find_dangerous_role_attributes(c)
    assert sorted(found) == sorted(
        [
            *(f"{role}: {attribute}" for attribute in attributes),
            f"{role}: member of pg_write_all_data",
            f"{role}: sets session_replication_role",
        ]
    )


@pytest.mark.parametrize("role", [MIGRATOR, BACKUP])
def test_migrator_and_backup_bypass_rls(migrator_engine, role):
    with migrator_engine.connect() as c:
        bypass = c.scalar(
            text("select rolbypassrls from pg_catalog.pg_roles where rolname = :r"),
            {"r": role},
        )
    assert bypass is True


def test_guard_reports_a_missing_role(pg_admin_url, worker_db):
    with admin_probe(pg_admin_url, worker_db) as c:
        c.execute(text("ALTER ROLE kanakku_ai RENAME TO kanakku_ai_renamed"))
        found = find_dangerous_role_attributes(c)
    assert found == ["kanakku_ai: missing"]


# --- Object ownership (SR-09) ---


def test_runtime_roles_own_no_objects(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_objects_owned_by_runtime_roles(c) == []


def test_ownership_and_grant_guards_scan_runtime_roles_and_backup():
    assert set(RESTRICTED_ROLES) == SEVEN_ROLES - {"kanakku_migrator"}
    assert len(RESTRICTED_ROLES) == len(SEVEN_ROLES) - 1


@pytest.mark.parametrize("role", sorted(SEVEN_ROLES - {"kanakku_migrator"}))
def test_guard_reports_table_owned_by_runtime_role(pg_admin_url, worker_db, role):
    with admin_probe(pg_admin_url, worker_db) as c:
        _run(
            c,
            "create table ledger.owned_probe (x int)",
            f"alter table ledger.owned_probe owner to {role}",
        )
        found = find_objects_owned_by_runtime_roles(c)
    assert found == [f"{role} owns table ledger.owned_probe"]


def test_guard_reports_large_object_of_runtime_role(api_engine):
    # A large object is the one object a runtime role can create on its own.
    with api_engine.connect() as c:
        oid = c.scalar(text("select lo_create(0)"))
        found = find_objects_owned_by_runtime_roles(c)
        c.rollback()
    assert found == [f"kanakku_api owns large object {oid}"]


def test_ownership_guard_reports_a_missing_role(pg_admin_url, worker_db):
    with admin_probe(pg_admin_url, worker_db) as c:
        c.execute(text("ALTER ROLE kanakku_worker RENAME TO kanakku_worker_renamed"))
        found = find_objects_owned_by_runtime_roles(c)
    assert found == ["kanakku_worker: missing"]


# --- SECURITY DEFINER functions (SR-08) ---


def _definer(name: str, *, config: str = SAFE_SEARCH_PATH, kind: str = "function"):
    returns = "RETURNS int " if kind == "function" else ""
    return (
        f"CREATE {kind} {name}() {returns}LANGUAGE sql SECURITY DEFINER {config}"
        " AS $$ SELECT 1 $$"
    )


def _revoke(name: str, kind: str = "function") -> str:
    return f"REVOKE EXECUTE ON {kind} {name}() FROM PUBLIC"


def test_guard_reports_definer_function_without_search_path(migrator_engine):
    with migrator_engine.connect() as c:
        _run(
            c,
            _definer("ledger.guard_probe", config=""),
            _revoke("ledger.guard_probe"),
        )
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == ["ledger.guard_probe(): no search_path"]


def test_schema_has_no_unsafe_definer_functions(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_unsafe_definer_functions(c) == []


@pytest.mark.parametrize("schema", SCHEMAS)
def test_definer_guard_checks_every_module_schema(migrator_engine, schema):
    name = f"{schema}.guard_probe"
    with migrator_engine.connect() as c:
        _run(c, _definer(name, config=""), _revoke(name))
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == [f"{name}(): no search_path"]


@pytest.mark.parametrize(
    "config",
    [
        "SET search_path = pg_catalog",
        "SET search_path = ''",
        "SET search_path = pg_temp, pg_catalog",
        # One schema whose name holds a comma, not two schemas.
        "SET search_path = 'pg_catalog, pg_temp'",
    ],
    ids=["no_pg_temp", "empty", "pg_temp_first", "quoted_list"],
)
def test_guard_reports_search_path_without_pg_temp_last(migrator_engine, config):
    # Without pg_temp last, the temporary schema is searched first for relations.
    with migrator_engine.connect() as c:
        _run(
            c,
            _definer("ledger.guard_probe", config=config),
            _revoke("ledger.guard_probe"),
        )
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == ["ledger.guard_probe(): search_path does not end with pg_temp"]


def test_guard_reports_definer_function_executable_by_public(migrator_engine):
    with migrator_engine.connect() as c:
        c.execute(text(_definer("ledger.guard_probe")))
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == ["ledger.guard_probe(): executable by PUBLIC"]


def test_guard_reports_definer_function_not_owned_by_migrator(pg_admin_url, worker_db):
    with admin_probe(pg_admin_url, worker_db) as c:
        _run(c, _definer("ledger.guard_probe"), _revoke("ledger.guard_probe"))
        found = find_unsafe_definer_functions(c)
    assert found == [f"ledger.guard_probe(): owned by {SUPERUSER}"]


def test_guard_reports_definer_procedure(migrator_engine):
    with migrator_engine.connect() as c:
        _run(
            c,
            _definer("ledger.guard_probe", config="", kind="procedure"),
            _revoke("ledger.guard_probe", kind="procedure"),
        )
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == ["ledger.guard_probe(): no search_path"]


def test_guard_accepts_safe_definer_and_invoker_functions(migrator_engine):
    with migrator_engine.connect() as c:
        _run(
            c,
            _definer("ledger.guard_probe"),
            _revoke("ledger.guard_probe"),
            "CREATE FUNCTION ledger.invoker_probe() RETURNS int LANGUAGE sql"
            " AS $$ SELECT 1 $$",
        )
        found = find_unsafe_definer_functions(c)
        c.rollback()
    assert found == []


# --- Grants that row-level security does not cover ---


def test_runtime_roles_have_no_rls_bypassing_grants(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_rls_bypassing_grants(c) == []


@pytest.mark.parametrize("privilege", ["TRUNCATE", "REFERENCES", "TRIGGER"])
def test_guard_reports_rls_bypassing_grant(migrator_engine, privilege):
    # TRUNCATE empties every owner's rows: RLS does not apply to it.
    with migrator_engine.connect() as c:
        _run(
            c,
            "create table ledger.guard_probe (owner_id uuid)",
            *owner_rls_statements("ledger.guard_probe"),
            f"grant {privilege} on ledger.guard_probe to kanakku_api",
        )
        found = find_rls_bypassing_grants(c)
        c.rollback()
    assert found == [f"kanakku_api: {privilege} on ledger.guard_probe"]


@pytest.mark.parametrize("role", sorted(SEVEN_ROLES - {"kanakku_migrator"}))
def test_rls_bypassing_grant_guard_checks_every_restricted_role(migrator_engine, role):
    with migrator_engine.connect() as c:
        _run(
            c,
            "create table ops.guard_probe (x int)",
            f"grant truncate on ops.guard_probe to {role}",
        )
        found = find_rls_bypassing_grants(c)
        c.rollback()
    assert found == [f"{role}: TRUNCATE on ops.guard_probe"]


# --- Views and materialized views, which have no RLS of their own ---

VIEW_PROBES = (
    "create view reporting_ai.view_probe as select 1 as x",
    "create view documents.invoker_probe with (security_invoker = true)"
    " as select 1 as x",
    "create materialized view reporting.matview_probe as select 1 as x",
)
VIEW_FINDINGS = [
    "documents.invoker_probe: view",
    "reporting.matview_probe: materialized view",
    "reporting_ai.view_probe: view",
]


def test_schema_has_no_unreviewed_views(migrator_engine):
    with migrator_engine.connect() as c:
        assert find_unreviewed_views(c) == []


def test_guard_reports_views_and_materialized_views(pg_admin_url, worker_db):
    # A view owned by a BYPASSRLS role shows every owner's rows. security_invoker
    # alone does not make a view safe. A materialized view stores the rows.
    with admin_probe(pg_admin_url, worker_db) as c:
        _run(c, *VIEW_PROBES)
        found = find_unreviewed_views(c)
    assert found == VIEW_FINDINGS


def test_allowed_view_is_not_reported(pg_admin_url, worker_db, monkeypatch):
    monkeypatch.setattr(guards, "ALLOWED_VIEWS", frozenset({"documents.invoker_probe"}))
    with admin_probe(pg_admin_url, worker_db) as c:
        _run(c, *VIEW_PROBES)
        found = find_unreviewed_views(c)
    assert found == [
        "reporting.matview_probe: materialized view",
        "reporting_ai.view_probe: view",
    ]


@pytest.mark.parametrize("schema", SCHEMAS)
def test_view_guard_checks_every_module_schema(migrator_engine, schema):
    with migrator_engine.connect() as c:
        c.execute(text(f"create view {schema}.view_probe as select 1 as x"))
        found = find_unreviewed_views(c)
        c.rollback()
    assert found == [f"{schema}.view_probe: view"]
