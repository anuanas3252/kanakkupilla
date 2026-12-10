# Kanakkupilla

Kanakkupilla is a single-user personal finance web app. It covers a multi-currency double-entry ledger, planning, loans, remittances, documents, and AI-assisted questions and capture.

The requirements, architecture, security rules, tests, and design live in `documents/`.

Setup and usage instructions are added at the end of milestone M0.

Run `make help` to list the available commands.

## Prerequisites for `make scan`

`make scan` runs the dependency, static, secret, image, and licence scans (SEC-11). It needs these tools on your `PATH`:

- Docker, because the scan builds both images and scans them.
- `uv` and `pnpm`, with `pnpm install --frozen-lockfile` already run. `bandit`, `pip-audit`, and `pip-licenses` come from the `uv` dev group.
- `gitleaks` (tested with 8.30.1) and `trivy` (tested with 0.77.0). Download each release from its project's GitHub releases page, check the archive against the published checksums file, then copy the binary to a directory on your `PATH`. Do not pipe a download into a shell.

`make scan` fails if a tool is missing or has no network. It never skips a scan. Accepted findings are listed with an owner, a reason, a risk, and an expiry date in `documents/security-exceptions.md`.
