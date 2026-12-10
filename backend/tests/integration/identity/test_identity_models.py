"""The SQLAlchemy tables in `kanakku.modules.identity.models` match migration 0003.

Migrations are hand-written SQL, so nothing keeps the `Table` objects in step with
the database except this test.
"""

from sqlalchemy import text
from sqlalchemy.dialects import postgresql

from kanakku.modules.identity import models

COLUMNS = text(
    """
    SELECT column_name, data_type, is_nullable = 'YES'
    FROM information_schema.columns
    WHERE table_schema = :schema AND table_name = :table
    ORDER BY ordinal_position
    """
)
PRIMARY_KEY = text(
    """
    SELECT a.attname
    FROM pg_catalog.pg_index AS i
    JOIN pg_catalog.pg_attribute AS a
      ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)
    WHERE i.indrelid = CAST(:qualified AS regclass) AND i.indisprimary
    """
)
FOREIGN_KEYS = text(
    """
    SELECT a.attname, pg_catalog.format('%s.%s', rn.nspname, r.relname), c.confdeltype
    FROM pg_catalog.pg_constraint AS c
    JOIN pg_catalog.pg_attribute AS a
      ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
    JOIN pg_catalog.pg_class AS r ON r.oid = c.confrelid
    JOIN pg_catalog.pg_namespace AS rn ON rn.oid = r.relnamespace
    WHERE c.conrelid = CAST(:qualified AS regclass) AND c.contype = 'f'
    """
)
IDENTITY_TABLES = text(
    "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'identity'"
)
DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]


def test_every_identity_table_has_a_model(migrator_engine):
    with migrator_engine.connect() as c:
        tables = set(c.scalars(IDENTITY_TABLES))
    assert tables == {table.name for table in models.metadata.tables.values()}
    assert {table.schema for table in models.metadata.tables.values()} == {"identity"}


def test_models_match_the_database(migrator_engine):
    with migrator_engine.connect() as c:
        for table in models.metadata.tables.values():
            qualified = f"{table.schema}.{table.name}"
            expected = [
                (
                    column.name,
                    column.type.compile(dialect=DIALECT).lower(),
                    column.nullable,
                )
                for column in table.columns
            ]
            found = c.execute(COLUMNS, {"schema": table.schema, "table": table.name})
            assert [tuple(row) for row in found] == expected, qualified
            primary = set(c.scalars(PRIMARY_KEY, {"qualified": qualified}))
            assert primary == {column.name for column in table.primary_key}, qualified
            keys = {
                (column, target, action)
                for column, target, action in c.execute(
                    FOREIGN_KEYS, {"qualified": qualified}
                )
            }
            # confdeltype 'c' is ON DELETE CASCADE.
            assert keys == {
                (
                    key.parent.name,
                    f"{key.column.table.schema}.{key.column.table.name}",
                    "c" if key.ondelete == "CASCADE" else "a",
                )
                for key in table.foreign_keys
            }, qualified
