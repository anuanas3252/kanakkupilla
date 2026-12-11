SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

# Targets are grouped. Each group has its own .PHONY line so that later tasks can append a group.

# --- Help ---
.PHONY: help
help: ## List the available targets
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*## "} {printf "  %-24s %s\n", $$1, $$2}'

# --- Repository hygiene ---
.PHONY: check-gitignore
check-gitignore: ## Check that the ignore rules cover secrets and build output only
	@bash infra/scripts/check-gitignore.sh

# --- Static checks and unit tests ---
# Python commands run in backend/ through uv. --locked stops if uv.lock is out of date with
# pyproject.toml; run `uv lock` in backend/ after changing dependencies.
UV_RUN := uv run --locked --directory backend
# infra/scripts gets the backend ruff and mypy settings (the path is relative to backend/).
# The one relaxation there is that scripts may print (ruling G3).
INFRA_SCRIPTS := ../infra/scripts

# Web commands run the apps/web package scripts through pnpm. They need the dependencies from
# pnpm-lock.yaml: run `pnpm install --frozen-lockfile` after cloning and after the lockfile changes.
PNPM_WEB := pnpm --filter web
# The generated web client (packages/api-client). ESLint skips src/generated; tsc checks it.
PNPM_CLIENT := pnpm --filter @kanakku/api-client

.PHONY: lint typecheck boundaries test-unit
lint: ## Lint and check formatting (ruff, ESLint, raw-colour check) of the backend, infra/scripts, web and api-client
	$(UV_RUN) ruff check
	$(UV_RUN) ruff check --ignore T201 $(INFRA_SCRIPTS)
	$(UV_RUN) ruff format --check . $(INFRA_SCRIPTS)
	$(PNPM_WEB) lint
	$(PNPM_CLIENT) lint
	node apps/web/scripts/check-design-tokens.mjs

typecheck: ## Type-check the backend, its tests, infra/scripts, web and api-client (mypy strict, tsc strict)
	$(UV_RUN) mypy src tests $(INFRA_SCRIPTS)
	$(PNPM_WEB) typecheck
	$(PNPM_CLIENT) typecheck

boundaries: ## Check import boundaries (import-linter contracts and architecture tests)
	$(UV_RUN) lint-imports
	$(UV_RUN) pytest tests/architecture

test-unit: ## Run the backend unit and tooling tests in parallel, then the web unit tests
	$(UV_RUN) pytest tests/unit tests/tooling -n auto
	$(PNPM_WEB) test

# --- Secrets ---
.PHONY: setup-secrets
setup-secrets: ## Create the missing secrets for ENV=<dev|test|prod> in infra/secrets/ (never overwrites)
	python3 infra/scripts/setup_secrets.py --env "$(ENV)"

# --- Test stack ---
# The disposable test database (Compose project kanakku-test, 127.0.0.1:55432 or
# KANAKKU_TEST_PG_PORT). Every command names the project, so it touches nothing else.
TEST_COMPOSE := docker compose -p kanakku-test -f infra/compose/compose.test.yaml

.PHONY: test-stack-up test-stack-down
test-stack-up: ## Start the test database and wait until it is healthy (needs setup-secrets ENV=test)
	$(TEST_COMPOSE) up -d --wait --wait-timeout 120

test-stack-down: ## Stop the test database and delete its data
	$(TEST_COMPOSE) down -v

# --- Integration tests ---
# Each pytest-xdist worker clones its own database from a migrated template (TEST 4.1).
# The test PostgreSQL has mem_limit 1g and max_connections 100, and Docker's memory is
# shared with other projects on the host, so the default is 2 workers. Raise it with
# make test-int TEST_INT_WORKERS=auto.
TEST_INT_WORKERS ?= 2

# The EXIT trap removes the stack whatever happens after `up` starts (a failed start,
# failed tests, or Ctrl-C), and bash keeps the exit status of the failed step.
.PHONY: test-int
test-int: ## Start a fresh test stack, run the integration tests, then always remove the stack
	$(MAKE) --no-print-directory setup-secrets ENV=test
	trap '$(MAKE) --no-print-directory test-stack-down' EXIT; \
	$(MAKE) --no-print-directory test-stack-up; \
	$(UV_RUN) pytest tests/integration -n $(TEST_INT_WORKERS)

# --- API contract and generated client (AD-19, FRE-05, CON-08) ---
# packages/api-client holds the committed OpenAPI document (openapi.json) and the web client
# generated from it (src/generated). `gen-client` writes both. The export runs offline: it builds
# the app with dummy settings and needs no database. `test-contract` fails when a change to the API
# has not been followed by `make gen-client` and a commit: the snapshot test checks openapi.json,
# and the diff checks the generated client, including a file that the generator newly writes.
# The Schemathesis run needs the database, so it is part of `make test-int`.
CLIENT_DIR := packages/api-client

.PHONY: gen-client test-contract
gen-client: ## Export the OpenAPI document and regenerate the web client in packages/api-client
	$(UV_RUN) python -m kanakku.entrypoints.export_openapi ../$(CLIENT_DIR)/openapi.json
	$(PNPM_CLIENT) generate

test-contract: ## Check the OpenAPI snapshot, then that regenerating the web client changes nothing
	$(UV_RUN) pytest tests/contract
	$(MAKE) --no-print-directory gen-client
	git diff --exit-code -- $(CLIENT_DIR)
	@untracked="$$(git ls-files --others --exclude-standard -- $(CLIENT_DIR))"; \
		test -z "$$untracked" || { echo "test-contract: gen-client wrote files that git does not track:" >&2; echo "$$untracked" >&2; exit 1; }

# --- Images ---
# kanakku/api is the python-base image with the api extra. kanakku/caddy-web is the web bundle
# inside the Caddy image. Both build from the repository root, so .dockerignore applies.
IMAGE_TAG ?= dev

# The checks run after the build, so a green `make build` means:
#   - the api image runs as uid 10001 and has no AI libraries (the ai extra is not installed)
#     and no dev package (pytest comes only from the dev group, so it guards `--no-dev` now,
#     while the ai extra is still empty);
#   - the api image has no pip, ensurepip, setuptools or wheel in its base interpreter, no
#     pip command, and still starts: alembic, uvicorn and kanakku import and alembic runs;
#   - the caddy-web image runs as uid 10002, starts with every capability dropped, a read-only
#     root and no-new-privileges (the SR-30 flags), and its binary has no file capabilities;
#   - the Caddyfile is valid.
# Each import must fail with ModuleNotFoundError, so a broken image cannot pass by crashing.
.PHONY: build
build: ## Build the kanakku/api and kanakku/caddy-web images (tag IMAGE_TAG, default dev) and check them
	docker build -f infra/images/python-base/Dockerfile --build-arg EXTRA=api -t kanakku/api:$(IMAGE_TAG) .
	docker build -f infra/images/caddy-web/Dockerfile -t kanakku/caddy-web:$(IMAGE_TAG) .
	test "$$(docker run --rm kanakku/api:$(IMAGE_TAG) id -u)" = 10001
	for lib in langchain langgraph langfuse pytest; do \
		if out=$$(docker run --rm kanakku/api:$(IMAGE_TAG) python -c "import $$lib" 2>&1); then \
			echo "kanakku/api:$(IMAGE_TAG) can import $$lib"; exit 1; \
		fi; \
		grep -q "ModuleNotFoundError: No module named '$$lib'" <<<"$$out" \
			|| { echo "import $$lib failed for the wrong reason: $$out"; exit 1; }; \
	done
	for lib in pip ensurepip setuptools pkg_resources wheel; do \
		if out=$$(docker run --rm kanakku/api:$(IMAGE_TAG) /usr/local/bin/python3 -c "import $$lib" 2>&1); then \
			echo "the base interpreter of kanakku/api:$(IMAGE_TAG) can import $$lib"; exit 1; \
		fi; \
		grep -q "ModuleNotFoundError: No module named '$$lib'" <<<"$$out" \
			|| { echo "import $$lib failed for the wrong reason: $$out"; exit 1; }; \
	done
	pips="$$(docker run --rm kanakku/api:$(IMAGE_TAG) sh -c 'ls /usr/local/bin | grep -E "^pip" || true')"; \
		test -z "$$pips" || { echo "kanakku/api:$(IMAGE_TAG) has pip commands: $$pips"; exit 1; }
	docker run --rm kanakku/api:$(IMAGE_TAG) python -c "import alembic, uvicorn, kanakku"
	docker run --rm kanakku/api:$(IMAGE_TAG) alembic --version
	docker run --rm -e KANAKKU_HOSTNAME=kanakku.localhost -e KANAKKU_TLS_MODE=internal \
		kanakku/caddy-web:$(IMAGE_TAG) caddy validate --config /etc/caddy/Caddyfile
	test "$$(docker run --rm --entrypoint id kanakku/caddy-web:$(IMAGE_TAG) -u)" = 10002
	docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges:true \
		kanakku/caddy-web:$(IMAGE_TAG) caddy version
	caps="$$(docker run --rm kanakku/caddy-web:$(IMAGE_TAG) getcap /usr/bin/caddy)"; \
		test -z "$$caps" || { echo "caddy has file capabilities: $$caps"; exit 1; }

# --- Security scans (SEC-11, MNT-05, SR-29, SECURITY 9) ---
# Needs gitleaks and trivy on PATH (see README), Docker, and the web dependencies
# (`pnpm install --frozen-lockfile`). `scan` builds the images first, so trivy scans what the
# source builds now. The steps run in order and the first failure stops the scan. No step is
# skipped: a missing tool, no network, or an empty report fails the scan.
#   1. documents/security-exceptions.md: every row complete, none expired.
#   2. pip-audit on the locked production set. `uv export` has already resolved it and
#      pinned every hash, so --disable-pip audits exactly those pins and needs no venv or
#      resolver. --no-emit-project leaves out `-e .`, the project itself. The ignore list is
#      the unexpired exception IDs, and the script prints nothing if its own check fails.
#   3. pnpm audit of the production web dependencies.
#   4. Bandit on the backend source.
#   5. gitleaks on the whole git history (.gitleaks.toml lists the fake test credentials).
#   6. trivy on both images. It reads them through the Docker socket. Its ignore file holds
#      the same unexpired exception IDs (and is empty when there are none). trivy scans both
#      images before the step fails, so one run lists every finding.
#   7. Licences: pip-licenses on a fresh environment with the production extras only (no dev
#      group) and `pnpm -r licenses` on the production web dependencies of every workspace
#      package (without -r, pnpm reads only the empty root package and prints `{}`).
#      check_licenses.py fails on any AGPL package, on an unknown or blank licence, and on an
#      empty or unreadable report.
SCAN_IMAGES := kanakku/api:$(IMAGE_TAG) kanakku/caddy-web:$(IMAGE_TAG)

.PHONY: scan
scan: build ## Scan dependencies, source, secrets, images and licences; fail on expired exceptions (needs gitleaks, trivy)
	$(UV_RUN) python $(INFRA_SCRIPTS)/check_exceptions.py
	ignore="$$($(UV_RUN) python $(INFRA_SCRIPTS)/check_exceptions.py --pip-audit-args)"; \
	uv export --directory backend --frozen --no-dev --all-extras --no-emit-project --format requirements-txt \
		| $(UV_RUN) pip-audit -r /dev/stdin --strict --disable-pip $$ignore
	pnpm audit --prod --audit-level high
	$(UV_RUN) bandit -r src -q
	gitleaks detect --no-banner --redact
	ignorefile="$$(mktemp)"; trap 'rm -f "$$ignorefile"' EXIT; \
	$(UV_RUN) python $(INFRA_SCRIPTS)/check_exceptions.py --ids > "$$ignorefile"; \
	rc=0; for image in $(SCAN_IMAGES); do \
		trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 \
			--ignorefile "$$ignorefile" "$$image" || rc=1; \
	done; exit $$rc
	dir="$$(mktemp -d)"; trap 'rm -rf "$$dir"' EXIT; \
	UV_PROJECT_ENVIRONMENT="$$dir/venv" uv sync --directory backend --frozen --no-dev --all-extras --no-install-project; \
	$(UV_RUN) pip-licenses --python "$$dir/venv/bin/python" --from=mixed --format=json > "$$dir/pip.json"; \
	pnpm -r licenses list --prod --json > "$$dir/pnpm.json"; \
	$(UV_RUN) python $(INFRA_SCRIPTS)/check_licenses.py --pip "$$dir/pip.json" --pnpm "$$dir/pnpm.json"

# --- Admin CLI ---
# The admin commands run as kanakku_migrator, in a one-off container of the `migrate` service
# of the production stack (the API role may not create the owner or change the maintenance
# flag). `kanakku-cli` is on the image PATH. LOGIN and REASON reach the recipe as environment
# variables (Make exports command-line variables), so the shell quotes them and a value cannot
# add arguments. create-owner asks for the password, then prints the TOTP secret and the
# recovery codes once.
PROD_COMPOSE := docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml
KANAKKU_CLI := $(PROD_COMPOSE) run --rm migrate kanakku-cli

.PHONY: create-owner maintenance-on maintenance-off revoke-sessions
create-owner: ## Create the single owner for LOGIN=<name> (asks for the password; shows the TOTP secret and codes once)
	@test -n "$${LOGIN:-}" || { echo "usage: make create-owner LOGIN=<name>" >&2; exit 2; }
	$(KANAKKU_CLI) create-owner --login "$$LOGIN"

maintenance-on: ## Turn maintenance mode on, so unsafe requests get 503 (optional REASON="one line")
	$(KANAKKU_CLI) maintenance on $${REASON:+--reason "$$REASON"}

maintenance-off: ## Turn maintenance mode off
	$(KANAKKU_CLI) maintenance off

# Incident step 1 (SECURITY 8): the owner must sign in again. It prints no secret.
revoke-sessions: ## Revoke every session of the owner (incident step 1, SECURITY 8)
	$(KANAKKU_CLI) revoke-sessions

# --- Compose stacks (ARCHITECTURE 14.2) ---
# Production is project kanakku-prod with infra/compose/env/prod.env. Development is
# kanakku-dev with dev.env and compose.dev.yaml on top: its own volumes, secrets and host
# name. Both publish 127.0.0.1:80 and :443, so run one at a time. First create the secrets
# (make setup-secrets ENV=prod or ENV=dev) and copy the env file from its .example.
#
# Before a stack starts, the recipe renders the config of the real env file once and checks it
# twice. check_secret_access.py checks that every service can read its secret files the way a
# native Docker Engine decides it (mode, owner, group), and that no other host user can reach
# them. Docker Desktop shows every mounted file as owned by the reader, so a wrong mode or
# KANAKKU_SECRETS_GID would only fail on a native engine (CI, a Linux server).
# check_compose_policy.py checks the same config against the container policy (SR-30) with
# the host ports of the stack (443 and 80), so a setting in prod.env or dev.env, such as
# KANAKKU_BIND_ADDRESS=0.0.0.0, cannot publish the stack on every interface. `make lint-infra`
# reads only the .example env files. A violation stops the recipe before `up`.
#
# The stacks run the images that `make build` tagged IMAGE_TAG (default dev).
export KANAKKU_IMAGE_TAG = $(IMAGE_TAG)
DEV_COMPOSE := docker compose -p kanakku-dev --env-file infra/compose/env/dev.env -f infra/compose/compose.yaml -f infra/compose/compose.dev.yaml

.PHONY: up dev down migrate
up: ## Start the production stack (kanakku-prod): migrate, then api and caddy; wait until healthy
	cfg="$$($(PROD_COMPOSE) config --format json)"; \
	python3 infra/scripts/check_secret_access.py <<<"$$cfg"; \
	python3 infra/scripts/check_compose_policy.py --ports 443,80 <<<"$$cfg"
	$(PROD_COMPOSE) up -d --wait

dev: ## Start the development stack (kanakku-dev): Vite and API reload behind Caddy; wait until healthy
	cfg="$$($(DEV_COMPOSE) config --format json)"; \
	python3 infra/scripts/check_secret_access.py <<<"$$cfg"; \
	python3 infra/scripts/check_compose_policy.py --ports 443,80 <<<"$$cfg"
	$(DEV_COMPOSE) up -d --wait

# Production stops with the flags that started it. A host without prod.env never ran it
# (make up needs the file), so that line is skipped there. Development stops by its project
# name, so dev.env need not exist. Neither line removes a volume: the data stays.
down: ## Stop the production and development stacks (the data volumes stay)
	if [ -f infra/compose/env/prod.env ]; then $(PROD_COMPOSE) down; fi
	docker compose -p kanakku-dev down

migrate: ## Run the database migrations of the production stack once (as kanakku_migrator)
	$(PROD_COMPOSE) run --rm migrate

# SR-30, CMP-03: the resolved production, development and end-to-end configs must pass the
# container policy (check_compose_policy.py). The real env files are ignored by Git, so this
# reads the .example files. Compose reads an env file only to fill in variables, and resolves
# the paths in it against the directory of compose.yaml, so the examples give the same config
# as a copy. `config` only renders the files: it needs the Docker CLI with Compose, not a
# running daemon. --ports pins the host ports of each stack (G8b): the end-to-end stack must
# replace 443 and 80, not add to them, so it can run next to the others.
.PHONY: lint-infra
lint-infra: ## Check the production, development and end-to-end Compose configs against the container policy
	docker compose -p kanakku-prod --env-file infra/compose/env/prod.env.example \
		-f infra/compose/compose.yaml config --format json \
		| python3 infra/scripts/check_compose_policy.py --ports 443,80
	docker compose -p kanakku-dev --env-file infra/compose/env/dev.env.example \
		-f infra/compose/compose.yaml -f infra/compose/compose.dev.yaml config --format json \
		| python3 infra/scripts/check_compose_policy.py --ports 443,80
	docker compose -p kanakku-e2e --env-file infra/compose/env/e2e.env.example \
		-f infra/compose/compose.yaml -f infra/compose/compose.e2e.yaml config --format json \
		| python3 infra/scripts/check_compose_policy.py --ports 9443,9080

# --- End-to-end tests (TEST 4.3, ruling T32) ---
# `make test-e2e` runs the Playwright tests in apps/web/e2e (needs Chromium:
# `pnpm --filter web exec playwright install chromium`). In order:
#   1. setup-secrets ENV=test: the e2e stack reads the secrets of infra/secrets/test.
#   2. build: the kanakku/ images, tagged IMAGE_TAG.
#   3. A fresh e2e.env from e2e.env.example, then the secret pre-flight of `make up`
#      (check_secret_access.py), with KANAKKU_SECRETS_GID set to the `id -g` of the user who
#      runs this, the user whose setup-secrets made the files. Compose takes a variable from
#      the environment before the env file.
#   4. Compose project kanakku-e2e (compose.yaml and compose.e2e.yaml) `up --wait`: production
#      images and settings, https://e2e.kanakku.localhost:9443, host ports 9443 and 9080 only.
#   5. Playwright, every project. The `stack` project creates the owner with the command in
#      KANAKKU_E2E_COMPOSE, so it runs no Docker command of its own making. The `design`
#      project needs no stack: Playwright starts the Vite dev server on 127.0.0.1:5173.
#   6. `down -v`: the EXIT trap removes the stack and its volumes whatever happens after the
#      pre-flight (a failed start, failed tests, or Ctrl-C), and bash keeps the exit status.
# One run at a time: the stack has fixed ports.
E2E_ENV_EXAMPLE := infra/compose/env/e2e.env.example
E2E_ENV_FILE := infra/compose/env/e2e.env
E2E_COMPOSE := docker compose -p kanakku-e2e --env-file $(E2E_ENV_FILE) -f infra/compose/compose.yaml -f infra/compose/compose.e2e.yaml

.PHONY: test-e2e
test-e2e: ## Build the images, run the Playwright tests on a fresh kanakku-e2e stack, then always remove it
	$(MAKE) --no-print-directory setup-secrets ENV=test
	$(MAKE) --no-print-directory build
	cp $(E2E_ENV_EXAMPLE) $(E2E_ENV_FILE)
	export KANAKKU_SECRETS_GID="$$(id -g)"; \
	$(E2E_COMPOSE) config --format json | python3 infra/scripts/check_secret_access.py; \
	trap '$(E2E_COMPOSE) down -v --remove-orphans' EXIT; \
	$(E2E_COMPOSE) up -d --wait --wait-timeout 300; \
	KANAKKU_E2E_COMPOSE="$(E2E_COMPOSE)" $(PNPM_WEB) exec playwright test

# --- CI gate and acceptance tests (TEST 4.3 and 7, ARCHITECTURE 15) ---
# `make ci` runs the same gates as the CI workflow, in the order of ARCHITECTURE 15. It stops at
# the first failure. test-int, scan, build and test-e2e need Docker. scan needs gitleaks and
# trivy (see README). `scan` builds the images first, so the later `build` finds them cached.
# The recipe is one sub-make per gate so that tests/tooling/test_makefile.py can read the order.
.PHONY: ci
ci: ## Run every CI gate in order (needs Docker, gitleaks, trivy, and a browser for the e2e tests)
	$(MAKE) --no-print-directory check-gitignore
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory lint-infra
	$(MAKE) --no-print-directory typecheck
	$(MAKE) --no-print-directory boundaries
	$(MAKE) --no-print-directory test-unit
	$(MAKE) --no-print-directory test-property
	$(MAKE) --no-print-directory test-contract
	$(MAKE) --no-print-directory test-int
	$(MAKE) --no-print-directory scan
	$(MAKE) --no-print-directory build
	$(MAKE) --no-print-directory check-design-bundle
	$(MAKE) --no-print-directory check-style-injection
	$(MAKE) --no-print-directory test-e2e
	$(UV_RUN) python $(INFRA_SCRIPTS)/at_report.py

# pytest exits with status 5 when a folder has no tests yet. These folders are empty until their
# milestones add tests, so status 5 is accepted. Any other non-zero status fails the target.
.PHONY: test-property test-ai test-recovery test-perf
test-property: ## Run the Hypothesis property tests (none until M1)
	$(UV_RUN) pytest tests/property || [ $$? -eq 5 ]

test-ai: ## Run the AI evaluation with fake models (none until M4)
	$(UV_RUN) pytest tests/ai_eval || [ $$? -eq 5 ]

test-recovery: ## Run the backup and restore drills (none until M1)
	$(UV_RUN) pytest tests/recovery || [ $$? -eq 5 ]

test-perf: ## Run the performance runs on the reference workload (none until M6)
	$(UV_RUN) pytest tests/perf || [ $$? -eq 5 ]

# `make test-at ID=AT-07` runs one scenario at every level: the Python tests tagged
# @pytest.mark.at("AT-07"), then the Playwright tests with @AT-07 in the title. Either side may
# have no tests (pytest status 5, and --pass-with-no-tests for Playwright). A scenario at the
# integration level needs the test stack (make test-stack-up), and one at the end-to-end level
# needs the e2e stack that `make test-e2e` starts.
.PHONY: test-at
test-at: ## Run one acceptance scenario at any level: make test-at ID=AT-07
	@[[ "$(ID)" =~ ^AT-[0-9]{2}$$ ]] || { echo "usage: make test-at ID=AT-07 (an ID is AT- and two digits)" >&2; exit 2; }
	$(UV_RUN) pytest --at $(ID) || [ $$? -eq 5 ]
	$(PNPM_WEB) exec playwright test --grep @$(ID) --pass-with-no-tests

# DS-20: the design guide (the /_design route) is a development tool and must not ship. The
# production bundle must not contain its marker. The check fails closed: a failed build, or a
# build that wrote no index.html, is an error, not a clean bundle. grep status 1 means "not
# found"; any other status fails (0 found, 2 error). `! grep` would not stop under `set -e`.
WEB_DIST ?= apps/web/dist
DESIGN_GUIDE_MARKER := data-design-guide

.PHONY: check-design-bundle
check-design-bundle: ## Build the web app for production and fail if the design guide is in it (DS-20)
	$(PNPM_WEB) build
	@test -f "$(WEB_DIST)/index.html" || { echo "check-design-bundle: $(WEB_DIST)/index.html is missing, so the build wrote no bundle" >&2; exit 1; }
	@rc=0; found="$$(grep -rl -e '$(DESIGN_GUIDE_MARKER)' "$(WEB_DIST)")" || rc=$$?; \
		if [ $$rc -eq 0 ]; then \
			echo "check-design-bundle: $(DESIGN_GUIDE_MARKER) is in the production bundle (DS-20):" >&2; \
			echo "$$found" >&2; exit 1; \
		elif [ $$rc -ne 1 ]; then \
			echo "check-design-bundle: grep failed with status $$rc" >&2; exit 1; \
		fi; \
		echo "check-design-bundle: $(DESIGN_GUIDE_MARKER) is not in $(WEB_DIST)"

# SR-24, ADR 0001: the CSP has no `style-src` and no nonce, so the browser blocks every <style>
# element that a script adds. sonner and react-style-singleton (Radix modals) add one by default,
# and pnpm patches stop them. This check builds the bundle and fails if it can still add one. The
# script holds the forbidden forms and the explicit allowlist of reported injectors. It fails
# closed in the same way as check-design-bundle: a failed build stops the recipe, and the script
# exits 2 (not 0) when dist has no index.html or no script, and 1 when it finds a forbidden form.
# `abspath` is needed because `uv run --directory backend` changes the working directory.
.PHONY: check-style-injection
check-style-injection: ## Build the web app for production and fail if it can add a <style> element at runtime (SR-24)
	$(PNPM_WEB) build
	$(UV_RUN) python $(INFRA_SCRIPTS)/check_style_injection.py "$(abspath $(WEB_DIST))"
