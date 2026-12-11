# Kanakkupilla

Kanakkupilla is a single-user personal finance web app. It covers a multi-currency double-entry ledger, planning, loans, remittances, documents, and AI-assisted questions and capture.

The requirements, architecture, security rules, tests, and design live in `documents/`.

Run `make help` to list the available commands. Every command in this file runs from the repository root.

## Prerequisites

- Docker with a recent Compose v2 (the `docker compose` command). The end-to-end stack uses the `!override` merge tag, and the health checks use `start_interval`, so keep Docker Engine and Compose up to date.
- `uv`. It installs the Python version that the backend needs (3.14) the first time you use it.
- Node.js LTS. The exact version is in `.node-version`.
- `pnpm`. The exact version is the `packageManager` field in `package.json`. Run `corepack enable` and Corepack installs that version.

`make scan` needs two more tools. See [Prerequisites for `make scan`](#prerequisites-for-make-scan).

Install the web dependencies once after you clone, and again whenever `pnpm-lock.yaml` changes:

```bash
pnpm install --frozen-lockfile
```

The Python dependencies install themselves on the first `uv run`.

## Run the app on this machine

This starts the production stack: the Compose project `kanakku-prod`. Only Caddy publishes ports, and it binds to `127.0.0.1`.

1. Create the secrets. This writes `infra/secrets/prod/` (directory mode 0700, files mode 0640). The files are readable by your group, and the `api` and `migrate` containers join that group to read them. It never overwrites a value, so it is safe to run again, and it sets mode 0640 on files that an older version made with mode 0600.

   ```bash
   make setup-secrets ENV=prod
   ```

   Keep an offline copy of `infra/secrets/prod/app_encryption_key`. Without it, encrypted data cannot be read. See `documents/runbooks/deploy-phase1.md`.

2. Copy the settings file. The defaults serve `https://kanakku.localhost` and bind to `127.0.0.1`. `infra/compose/env/prod.env` is ignored by Git. Set `KANAKKU_SECRETS_GID` in it to the output of `id -g` (the example has 1000). If it is wrong, `make up` stops and prints the value to use.

   ```bash
   cp -n infra/compose/env/prod.env.example infra/compose/env/prod.env
   id -g
   ```

3. Build the images, then start the stack. `make up` runs the database migrations first, then starts the API and Caddy, and waits until they are healthy.

   ```bash
   make build
   make up
   ```

4. Create the owner. The command asks for a password twice (12 to 1,024 characters). It then prints the authenticator secret and 10 recovery codes once. Store them now.

   ```bash
   make create-owner LOGIN=<name>
   ```

   A second run fails. The instance has exactly one owner.

5. Trust the local certificate (next section), then open `https://kanakku.localhost` and sign in with the password and an authenticator code. If the name does not resolve on your machine, add `127.0.0.1 kanakku.localhost` to your hosts file.

Do not put real financial data in the stack yet. Backups and the restore drill arrive in milestone M1. See the runbook.

## Trust the Caddy local CA

In Phase 1, Caddy signs the HTTPS certificate with its own local CA. Your browser shows a warning until you trust that CA. Do not click through the warning. Copy the CA certificate out of the `caddy` container, then trust it:

```bash
docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt ./kanakku-local-root.crt
```

- macOS: `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain kanakku-local-root.crt`
- Debian or Ubuntu: `sudo cp kanakku-local-root.crt /usr/local/share/ca-certificates/kanakku-local-root.crt && sudo update-ca-certificates`. Firefox and Chrome on Linux keep their own list, so also import the file in the browser's certificate settings, under Authorities.
- Windows: import the file into "Trusted Root Certification Authorities".

Restart the browser afterwards. The CA lives in the `caddy_data` volume. If you delete that volume, Caddy makes a new CA and you must trust it again. The copied file holds only the public certificate, so it is safe to keep or delete.

## Develop

The development stack is a separate Compose project, `kanakku-dev`, with its own secrets and its own host name, `dev.kanakku.localhost`. It runs the Vite dev server behind Caddy and mounts the source, so edits reload. Use synthetic data only. Never point it at production volumes.

```bash
make setup-secrets ENV=dev
cp -n infra/compose/env/dev.env.example infra/compose/env/dev.env
make build
make dev
```

`make build` comes first because the stacks never pull the `kanakku/` images. On a fresh clone, `make dev` stops with "No such image" without it.

Set `KANAKKU_SECRETS_GID` in `dev.env` in the same way. The `web-dev` service runs as uid 1000 (the `node` user), so on a native Docker Engine that uid must own the repository, as the first user of a Linux host does. Its network is internal, so it cannot download `pnpm`. It runs the release that `package.json` names from the host's Corepack cache, which the compose file mounts read-only from `${COREPACK_HOME:-$HOME/.cache/node/corepack}`. Install the web dependencies on the host first (see Prerequisites), so that the cache holds that release. Trust the CA of the development stack as for production. Its `cp` command takes the development project and files:

```bash
docker compose -p kanakku-dev --env-file infra/compose/env/dev.env \
  -f infra/compose/compose.yaml -f infra/compose/compose.dev.yaml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt ./kanakku-dev-root.crt
```

Before you push, run `make ci` (see below).

## Other commands

| Command | What it does |
|---|---|
| `make setup-secrets ENV=<dev\|test\|prod>` | creates the missing secret files in `infra/secrets/<env>` and never overwrites a value |
| `make build` | builds the `kanakku/api` and `kanakku/caddy-web` images and checks them. The stacks never pull these images, so run it before `make up` or `make dev` |
| `make up` | starts the production stack (`kanakku-prod`): migrate, then `api` and `caddy`, and waits until they are healthy. It first checks that every container can read its secret files, that no other host user can, and that the config of your `prod.env` passes the Compose policy (for example, it refuses `KANAKKU_BIND_ADDRESS=0.0.0.0`) |
| `make dev` | starts the development stack (`kanakku-dev`) in the same way, with the `dev.env` file |
| `make down` | stops the production and development stacks. The data volumes stay |
| `make migrate` | runs the database migrations of the production stack once, as `kanakku_migrator` |
| `make create-owner LOGIN=<name>` | creates the single owner. It asks for the password, then shows the authenticator secret and the recovery codes once |
| `make maintenance-on`, `make maintenance-off` | turns maintenance mode on (optional `REASON="one line"`) or off. While it is on, unsafe requests get `503`, except sign-out |
| `make revoke-sessions` | revokes every session of the owner, so the owner must sign in again. It is step 1 of the incident response in `documents/SECURITY.md` |
| `make gen-client` | exports the OpenAPI document and regenerates the web client in `packages/api-client`. Commit the result |

## Tests and checks

Run the first block after every change. The Docker blocks start only our own Compose projects (`kanakku-test` and `kanakku-e2e`) and never touch other containers.

| Command | What it runs |
|---|---|
| `make lint` | ruff on the backend and `infra/scripts`, ESLint, and the raw-colour check |
| `make typecheck` | mypy strict on the backend, its tests and `infra/scripts`, and `tsc` on the web app |
| `make boundaries` | the import-linter contracts and the architecture tests |
| `make lint-infra` | the Compose policy check on the production, development and end-to-end configs, from their `.example` env files: published ports and the exact host ports of each stack (443 and 80, and 9443 and 9080 for end-to-end), capabilities, internal networks, image pinning and `pull_policy: never` for `kanakku/` images, literal secrets in the environment, non-root users, health checks, and log rotation |
| `make test-unit` | backend unit and tooling tests, then the web unit tests |
| `make test-property` | Hypothesis tests. None exist until M1 |
| `make test-contract` | the OpenAPI snapshot, then a check that regenerating the web client changes nothing. The Schemathesis fuzz run is part of `make test-int` |
| `make test-int` | a fresh PostgreSQL test stack (`kanakku-test`, `127.0.0.1:55432`), then the integration tests, then it removes the stack. `TEST_INT_WORKERS=2` is the default. Raise it with `make test-int TEST_INT_WORKERS=auto` only if Docker has the memory |
| `make test-e2e` | Playwright with axe against a stack on `127.0.0.1:9443` (`kanakku-e2e`) |
| `make test-at ID=AT-07` | one acceptance scenario: the Python tests tagged `@pytest.mark.at("AT-07")` and the Playwright tests with `@AT-07` in the title |
| `make test-ai`, `make test-recovery`, `make test-perf` | the AI evaluation, the restore drills, and the performance runs. None exist until their milestones |
| `make check-design-bundle` | builds the web app for production and fails if the design guide (`data-design-guide`, route `/_design`) is in the bundle (DS-20) |
| `make check-style-injection` | builds the web app for production and fails if the bundle can add a `<style>` element at runtime, which the strict CSP blocks (SR-24, [ADR 0001](documents/adr/0001-sonner-runtime-style-injection.md)) |
| `make scan` | dependency, static, secret, image, and licence scans. Needs `gitleaks` and `trivy` |
| `make ci` | every gate in the order of ARCHITECTURE section 15, ending with the acceptance coverage report |

`make ci` stops at the first failure. GitHub Actions runs the same gates as four jobs (`checks`, `integration`, `security`, `e2e`) on every push to `dev` and `main` and on every pull request: `.github/workflows/ci.yml`.

The acceptance coverage report (`infra/scripts/at_report.py`) lists the AT scenarios that have no tagged test. It fails only for scenarios owned by a milestone that `backend/tests/acceptance_map.toml` marks as completed. M0 owns none.

A scenario tested at the integration level needs the test database first: run `make setup-secrets ENV=test` and `make test-stack-up`, then `make test-at ID=...`, then `make test-stack-down`. The Python side prints a message when no test carries the ID.

To run one backend test: `cd backend && uv run pytest tests/unit/kernel/test_errors.py::test_rate_limited_requires_retry_after`. To run one web test: `pnpm --filter web exec vitest run src/shared/ui/index.test.ts`.

## Prerequisites for `make scan`

`make scan` runs the dependency, static, secret, image, and licence scans (SEC-11). It needs these tools on your `PATH`:

- Docker, because the scan builds both images and scans them.
- `uv` and `pnpm`, with `pnpm install --frozen-lockfile` already run. `bandit`, `pip-audit`, and `pip-licenses` come from the `uv` dev group.
- `gitleaks` (tested with 8.30.1) and `trivy` (tested with 0.77.0). Download each release from its project's GitHub releases page, check the archive against the published checksums file, then copy the binary to a directory on your `PATH`. Do not pipe a download into a shell.

`make scan` fails if a tool is missing or has no network. It never skips a scan. Accepted findings are listed with an owner, a reason, a risk, and an expiry date in `documents/security-exceptions.md`.
