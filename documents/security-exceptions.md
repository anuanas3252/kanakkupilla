# Security Exceptions

This file lists the findings of `make scan` that the owner has accepted for a limited time (SECURITY Section 9, PRD Section 18, SR-29). The scan checks this file first. A row that is expired, incomplete, or malformed fails the scan.

## Rules

- Add a row only when the finding cannot be fixed now, for example because the pinned base image has no newer version. Fix a finding when the project can take the fix.
- Add a row only with the owner's approval.
- Every row needs all six columns. No cell may be empty.
- ID is the advisory ID that the scanner prints, for example a GHSA, CVE, or PYSEC number. It is one token with no spaces. `pip-audit` receives every ID that has not expired as `--ignore-vuln`, and `trivy` receives them in its ignore file. An ID applies wherever a scanner reports it, so name the image or package in Finding.
- Only `pip-audit` and `trivy` read this file. `pnpm audit`, Bandit, and gitleaks do not. A row here cannot silence a finding from those three tools.
- Finding says what is affected: the package and version, or the image, and what the advisory says.
- Owner is the person who accepted the risk.
- Reason says why the finding cannot be fixed now, and what would remove it.
- Risk says what the finding means for Kanakkupilla.
- Expiry is a date as `YYYY-MM-DD`, at most 90 days after the day the row is added. The exception holds until the day before the expiry date. On the expiry date the scan fails.
- Remove a row when the finding is fixed. Do not extend a row without a new decision by the owner.
- Do not put a pipe character in a cell. It splits the cell, and the scan then fails the row.

## Exceptions

| ID | Finding | Owner | Reason | Risk | Expiry |
|---|---|---|---|---|---|
| CVE-2026-78661 | kanakku/caddy-web image, usr/bin/caddy: golang.org/x/net v0.60.0 built into the Caddy binary. Denial of service through crafted HTML input in x/net/html. Trivy severity HIGH. Fixed in x/net 0.62.0. | owner | Approved by the owner on 2026-12-10. The Caddy binary comes from the pinned caddy:2 base, which is still the newest (checked 2026-12-10). Removed by a caddy:2 release built with x/net 0.62.0 or later, or by a custom build of Caddy. The expiry is 30 days after the row was added, so the scan fails on 2027-01-09 unless the owner takes a new decision before then (remove the row if a fixed caddy:2 is out). | Low, accepted by the owner on 2026-12-10. The attack needs HTML parsed by x/net/html. The Caddyfile uses no templates, response-rewrite, or other HTML-processing directive: it serves a static bundle and proxies to the API. | 2027-01-09 |
