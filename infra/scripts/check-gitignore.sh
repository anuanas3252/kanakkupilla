#!/usr/bin/env bash
# Check that the ignore rules cover secrets and build output and nothing else.
# Run from anywhere: the script moves to the repository root first.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

# Paths that must stay tracked (git check-ignore exits 1).
must_track=(
  infra/compose/env/prod.env.example
  apps/web/src/lib/utils.ts
  apps/web/src/shared/lib/cn.ts
  backend/src/kanakku/platform/web/app.py
  packages/api-client/src/generated/index.ts
  infra/compose/env/e2e.env.example
  apps/web/e2e/auth.spec.ts
  apps/web/e2e/design.spec.ts-snapshots/design-1440-design-linux.png
)

# Paths that must be ignored (git check-ignore exits 0).
must_ignore=(
  infra/secrets/prod/kanakku_db_password
  infra/compose/env/prod.env
  apps/web/node_modules/x
  backend/.venv/x
  apps/web/dist/index.html
  apps/web/playwright-report/index.html
  apps/web/test-results/x
  apps/web/e2e/.state/owner.json
  infra/compose/env/e2e.env
)

failures=0

# --no-index makes the answer depend on the patterns alone, not on what is tracked.
# Prints "ignored" or "tracked". Any other git exit code stops the script.
verdict() {
  local rc=0
  git check-ignore -q --no-index -- "$1" || rc=$?
  case "$rc" in
    0) echo ignored ;;
    1) echo tracked ;;
    *) echo "check-gitignore: git check-ignore failed ($rc) for $1" >&2; exit 2 ;;
  esac
}

for path in "${must_track[@]}"; do
  if [[ "$(verdict "$path")" != tracked ]]; then
    echo "FAIL: ignored but must not be: $path" >&2
    failures=$((failures + 1))
  fi
done

for path in "${must_ignore[@]}"; do
  if [[ "$(verdict "$path")" != ignored ]]; then
    echo "FAIL: not ignored but must be: $path" >&2
    failures=$((failures + 1))
  fi
done

if ((failures > 0)); then
  echo "check-gitignore: $failures wrong path(s)" >&2
  exit 1
fi

echo "check-gitignore: ok"
