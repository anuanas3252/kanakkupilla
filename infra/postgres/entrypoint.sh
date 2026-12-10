#!/usr/bin/env bash
# Entrypoint of the postgres service (infra/compose/compose.yaml and compose.test.yaml).
# It runs as root, copies the secrets to where the postgres user can read them, and
# then runs the image entrypoint, which drops to that user.
#
# Compose mounts each file secret into /run/secrets with its host owner and mode
# (setup_secrets.py writes mode 0640, owned by the host user). On a native Docker
# Engine the postgres user (uid 999) can read none of them, so 10-roles.sh could not
# read the role passwords. Docker Desktop hides this, because its file sharing shows
# every file as owned by whoever reads it. So the copy is unconditional (ruling T30).
# Root reads the files through CAP_DAC_OVERRIDE, and sets the owner of the copies
# through CAP_CHOWN and CAP_FOWNER: the compose file adds exactly those, and the
# SETUID and SETGID that the image entrypoint needs to drop to postgres.
#
# The copies go to /run/kanakku-secrets, a tmpfs that the compose file mounts. They
# live in memory and go away with the container. The script refuses any other kind of
# target, so a secret never lands in the container's writable layer.
set -euo pipefail

readonly SOURCE_DIR=/run/secrets
readonly TARGET_DIR=/run/kanakku-secrets

if [[ "$(stat --file-system --format=%T "$TARGET_DIR")" != tmpfs ]]; then
  echo "kanakku-postgres-entrypoint: $TARGET_DIR must be a tmpfs" >&2
  exit 1
fi
install --directory --owner=postgres --group=postgres --mode=0700 "$TARGET_DIR"
for file in "$SOURCE_DIR"/*; do
  install --owner=postgres --group=postgres --mode=0400 "$file" "$TARGET_DIR/${file##*/}"
done

exec docker-entrypoint.sh "$@"
