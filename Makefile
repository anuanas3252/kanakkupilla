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

.PHONY: lint typecheck boundaries test-unit
lint: ## Lint and check formatting (ruff, ESLint, raw-colour check) of the backend, infra/scripts and web
	$(UV_RUN) ruff check
	$(UV_RUN) ruff check --ignore T201 $(INFRA_SCRIPTS)
	$(UV_RUN) ruff format --check . $(INFRA_SCRIPTS)
	$(PNPM_WEB) lint
	node apps/web/scripts/check-design-tokens.mjs

typecheck: ## Type-check the backend, its tests, infra/scripts and web (mypy strict, tsc strict)
	$(UV_RUN) mypy src tests $(INFRA_SCRIPTS)
	$(PNPM_WEB) typecheck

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

# --- Images ---
# kanakku/api is the python-base image with the api extra. kanakku/caddy-web is the web bundle
# inside the Caddy image. Both build from the repository root, so .dockerignore applies.
IMAGE_TAG ?= dev

# The checks run after the build, so a green `make build` means:
#   - the api image runs as uid 10001 and has no AI libraries (the ai extra is not installed)
#     and no dev package (pytest comes only from the dev group, so it guards `--no-dev` now,
#     while the ai extra is still empty);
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
	docker run --rm -e KANAKKU_HOSTNAME=kanakku.localhost -e KANAKKU_TLS_MODE=internal \
		kanakku/caddy-web:$(IMAGE_TAG) caddy validate --config /etc/caddy/Caddyfile
	test "$$(docker run --rm --entrypoint id kanakku/caddy-web:$(IMAGE_TAG) -u)" = 10002
	docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges:true \
		kanakku/caddy-web:$(IMAGE_TAG) caddy version
	caps="$$(docker run --rm kanakku/caddy-web:$(IMAGE_TAG) getcap /usr/bin/caddy)"; \
		test -z "$$caps" || { echo "caddy has file capabilities: $$caps"; exit 1; }

# --- Admin CLI ---
# The admin commands run as kanakku_migrator, in a one-off container of the `migrate` service
# of the production stack (the API role may not create the owner or change the maintenance
# flag). `kanakku-cli` is on the image PATH. LOGIN and REASON reach the recipe as environment
# variables (Make exports command-line variables), so the shell quotes them and a value cannot
# add arguments. create-owner asks for the password, then prints the TOTP secret and the
# recovery codes once.
PROD_COMPOSE := docker compose -p kanakku-prod --env-file infra/compose/env/prod.env -f infra/compose/compose.yaml
KANAKKU_CLI := $(PROD_COMPOSE) run --rm migrate kanakku-cli

.PHONY: create-owner maintenance-on maintenance-off
create-owner: ## Create the single owner for LOGIN=<name> (asks for the password; shows the TOTP secret and codes once)
	@test -n "$${LOGIN:-}" || { echo "usage: make create-owner LOGIN=<name>" >&2; exit 2; }
	$(KANAKKU_CLI) create-owner --login "$$LOGIN"

maintenance-on: ## Turn maintenance mode on, so unsafe requests get 503 (optional REASON="one line")
	$(KANAKKU_CLI) maintenance on $${REASON:+--reason "$$REASON"}

maintenance-off: ## Turn maintenance mode off
	$(KANAKKU_CLI) maintenance off
