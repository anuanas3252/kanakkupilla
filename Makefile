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
# Web commands run the apps/web package scripts through pnpm. They need the dependencies from
# pnpm-lock.yaml: run `pnpm install --frozen-lockfile` after cloning and after the lockfile changes.
PNPM_WEB := pnpm --filter web

.PHONY: lint typecheck boundaries test-unit
lint: ## Lint and check formatting (ruff, ESLint)
	$(UV_RUN) ruff check
	$(UV_RUN) ruff format --check
	$(PNPM_WEB) lint

typecheck: ## Type-check the backend and web (mypy strict, tsc strict)
	$(UV_RUN) mypy src tests
	$(PNPM_WEB) typecheck

boundaries: ## Check import boundaries (import-linter contracts and architecture tests)
	$(UV_RUN) lint-imports
	$(UV_RUN) pytest tests/architecture

test-unit: ## Run the backend unit and tooling tests in parallel, then the web unit tests
	$(UV_RUN) pytest tests/unit tests/tooling -n auto
	$(PNPM_WEB) test
