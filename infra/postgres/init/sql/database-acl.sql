-- The database-level ACL of a kanakku database (Global Constraints, Roles; SR-09).
--
-- Run it while connected to the database it protects, as its owner or a superuser.
-- - infra/postgres/init/10-roles.sh applies it to `kanakku`.
-- - The integration harness (backend/tests/integration/harness.py) applies it to
--   `kanakku_template` and to every per-worker clone, because CREATE DATABASE does not
--   copy the database ACL.
-- Keep it plain SQL, with no psql meta-commands, and idempotent: both psql and psycopg
-- run it. The entrypoint of the postgres image runs only the top-level files of
-- /docker-entrypoint-initdb.d, so it does not run this file on its own.

-- 5. Nobody connects by default. PUBLIC loses TEMPORARY too, so no role can create
--    temporary tables.
-- 6. Each of the seven roles may connect, and gets nothing else.
DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format(
    'GRANT CONNECT ON DATABASE %I TO kanakku_migrator, kanakku_api, kanakku_ai, '
    || 'kanakku_indexer, kanakku_worker, kanakku_dispatcher, kanakku_backup',
    current_database()
  );
END
$$;

-- 7. Only the runtime roles may use the public schema, which holds the vector type.
--    The migrator owns the schema through pg_database_owner.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO
  kanakku_api, kanakku_ai, kanakku_indexer, kanakku_worker, kanakku_dispatcher;
