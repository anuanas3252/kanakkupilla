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

.PHONY: lint typecheck boundaries test-unit
lint: ## Lint and check formatting (ruff)
	$(UV_RUN) ruff check
	$(UV_RUN) ruff format --check

typecheck: ## Type-check the backend and its tests (mypy strict)
	$(UV_RUN) mypy src tests

boundaries: ## Check import boundaries (import-linter contracts and architecture tests)
	$(UV_RUN) lint-imports
	$(UV_RUN) pytest tests/architecture

test-unit: ## Run the backend unit and tooling tests in parallel
	$(UV_RUN) pytest tests/unit tests/tooling -n auto
