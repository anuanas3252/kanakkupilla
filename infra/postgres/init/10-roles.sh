#!/usr/bin/env bash
# Create the extension, the roles, and the kanakku database (Global Constraints, Roles;
# ARCHITECTURE 11.4). The postgres image runs this file once, as the postgres user, on
# an empty data directory, against a temporary server that listens only on its socket.
# Keep the file executable: the image then runs it in its own shell instead of sourcing
# it into the entrypoint.
#
# Passwords come from the Compose secrets pg_<role>_password (SR-10), through the copies
# that infra/postgres/entrypoint.sh makes in /run/kanakku-secrets: on a native Docker
# Engine the postgres user cannot read the mounted files in /run/secrets themselves.
# Each password reaches psql through the environment of that psql process only and is
# read with \getenv, and SQL uses it only as a :'quoted' psql variable. A password is
# never interpolated into a string and never appears in a process argument list.
set -euo pipefail

readonly SECRETS_DIR=/run/kanakku-secrets
# Steps 5 to 7, shared with the integration harness. BASH_SOURCE works whether the
# entrypoint runs this file or sources it.
DATABASE_ACL_SQL="$(dirname "${BASH_SOURCE[0]}")/sql/database-acl.sql"
readonly DATABASE_ACL_SQL
# Fail before any change, not after the roles and the database exist.
if [[ ! -r $DATABASE_ACL_SQL ]]; then
  echo "10-roles.sh: cannot read $DATABASE_ACL_SQL as uid $(id -u)" >&2
  exit 1
fi

# Print the content of one secret file. Fail if it is missing, unreadable, or empty:
# an empty password would leave the role without one.
read_secret() {
  local file="$SECRETS_DIR/$1" value
  if [[ ! -r $file ]]; then
    echo "10-roles.sh: cannot read $file as uid $(id -u)" >&2
    return 1
  fi
  value="$(<"$file")"
  if [[ -z $value ]]; then
    echo "10-roles.sh: $file is empty" >&2
    return 1
  fi
  printf '%s' "$value"
}

# Run the SQL on stdin. --file=- (not plain stdin) lets --single-transaction apply.
run_sql() {
  local dbname=$1
  shift
  psql -v ON_ERROR_STOP=1 --no-psqlrc --no-password --quiet \
    --username "${POSTGRES_USER:?}" --dbname "$dbname" "$@" --file=-
}

# Plain assignments, so that set -e stops the script when a secret is missing.
migrator_password="$(read_secret pg_kanakku_migrator_password)"
api_password="$(read_secret pg_kanakku_api_password)"
ai_password="$(read_secret pg_kanakku_ai_password)"
indexer_password="$(read_secret pg_kanakku_indexer_password)"
worker_password="$(read_secret pg_kanakku_worker_password)"
dispatcher_password="$(read_secret pg_kanakku_dispatcher_password)"
backup_password="$(read_secret pg_kanakku_backup_password)"

# 1. pgvector in template1, so every database created from it has the extension.
run_sql template1 <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
SQL

# 2. The roles with their attributes and statement timeouts.
# 3. kanakku_backup reads everything through pg_read_all_data.
# One transaction: either every role exists or none does.
KANAKKU_MIGRATOR_PASSWORD="$migrator_password" \
  KANAKKU_API_PASSWORD="$api_password" \
  KANAKKU_AI_PASSWORD="$ai_password" \
  KANAKKU_INDEXER_PASSWORD="$indexer_password" \
  KANAKKU_WORKER_PASSWORD="$worker_password" \
  KANAKKU_DISPATCHER_PASSWORD="$dispatcher_password" \
  KANAKKU_BACKUP_PASSWORD="$backup_password" \
  run_sql postgres --single-transaction <<'SQL'
-- An error message shows no statement context, so no password.
\set VERBOSITY terse
\getenv migrator_password KANAKKU_MIGRATOR_PASSWORD
\getenv api_password KANAKKU_API_PASSWORD
\getenv ai_password KANAKKU_AI_PASSWORD
\getenv indexer_password KANAKKU_INDEXER_PASSWORD
\getenv worker_password KANAKKU_WORKER_PASSWORD
\getenv dispatcher_password KANAKKU_DISPATCHER_PASSWORD
\getenv backup_password KANAKKU_BACKUP_PASSWORD

-- The server sees each password as a literal. Keep the statement text out of the
-- server log: not when a statement fails, not as a slow or sampled statement.
SET log_min_error_statement = panic;
SET log_statement = none;
SET log_min_duration_statement = -1;
SET log_min_duration_sample = -1;
SET log_transaction_sample_rate = 0;
SET password_encryption = 'scram-sha-256';

CREATE ROLE kanakku_migrator LOGIN BYPASSRLS
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'migrator_password';

CREATE ROLE kanakku_api LOGIN
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'api_password';
ALTER ROLE kanakku_api SET statement_timeout = '5s';

CREATE ROLE kanakku_ai LOGIN
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'ai_password';
ALTER ROLE kanakku_ai SET statement_timeout = '3s';

CREATE ROLE kanakku_indexer LOGIN
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'indexer_password';
ALTER ROLE kanakku_indexer SET statement_timeout = '60s';

CREATE ROLE kanakku_worker LOGIN
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'worker_password';
ALTER ROLE kanakku_worker SET statement_timeout = '30s';

CREATE ROLE kanakku_dispatcher LOGIN
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'dispatcher_password';
ALTER ROLE kanakku_dispatcher SET statement_timeout = '5s';

CREATE ROLE kanakku_backup LOGIN BYPASSRLS
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'backup_password';
GRANT pg_read_all_data TO kanakku_backup;
SQL

# 4. The database, owned by the migrator.
# CREATE DATABASE cannot run inside a transaction, so this session autocommits.
run_sql postgres <<'SQL'
CREATE DATABASE kanakku OWNER kanakku_migrator;
SQL

# 5. Nobody connects by default.
# 6. Each of the seven roles may connect.
# 7. Only the runtime roles may use the public schema, which holds the vector type.
# The integration harness applies the same file to its test databases.
run_sql kanakku --single-transaction <"$DATABASE_ACL_SQL"

# 8. PUBLIC loses CONNECT and TEMPORARY on the maintenance databases as well, so the
#    roles can connect to kanakku only. Only the superuser uses postgres and template1.
run_sql postgres --single-transaction <<'SQL'
REVOKE CONNECT, TEMPORARY ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE template1 FROM PUBLIC;
SQL
