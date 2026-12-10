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
