# Security Exceptions

This file lists the findings of `make scan` that the owner has accepted for a limited time (SECURITY Section 9, PRD Section 18, SR-29). The scan checks this file first. A row that is expired, incomplete, or malformed fails the scan.

## Rules

- Add a row only when the finding cannot be fixed now, for example because the pinned base image has no newer version. Fix a finding when the project can take the fix.
- Add a row only with the owner's approval.
- Every row needs all six columns. No cell may be empty.
- ID is the advisory ID that the scanner prints, for example a GHSA, CVE, or PYSEC number. It is one token with no spaces. `pip-audit` receives every ID that has not expired as `--ignore-vuln`, and `trivy` receives them in its ignore file. An ID applies wherever a scanner reports it, so name the image or package in Finding.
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
| CVE-2026-140044 | kanakku/caddy-web image, Alpine 3.24.4 base: busybox, busybox-binsh, and ssl_client 1.37.0-r31. BusyBox information disclosure through an unconfigured HTTP daemon document root. Trivy severity HIGH. Fixed in 1.37.0-r32. | owner | Pending owner approval. The pinned base caddy:2 digest (sha256:05d7be1e) is still the newest caddy:2 and ships r31 (checked 2026-12-10), so a digest bump cannot fix it today. Removed by a caddy:2 base that ships busybox 1.37.0-r32 or later, or by an apk upgrade in the runtime stage of infra/images/caddy-web/Dockerfile. | Low. The image runs only Caddy. No file in the repository starts the BusyBox httpd applet, and Caddy is the only listener (ports 8080 and 8443). | 2027-01-09 |
| CVE-2026-107494 | kanakku/caddy-web image, Alpine 3.24.4 base: libcrypto3 and libssl3 3.5.9-r0. OpenSSL denial of service through unbounded QUIC frame queueing. Trivy severity HIGH. Fixed in 3.5.10-r0. | owner | Pending owner approval. The pinned caddy:2 digest is still the newest and ships 3.5.9-r0 (checked 2026-12-10). Removed by a caddy:2 base that ships OpenSSL 3.5.10-r0 or later, or by an apk upgrade in the runtime stage. | Low. Caddy is a static Go binary that uses Go crypto, not libssl. No process in the image runs the OpenSSL QUIC server, and the Caddyfile serves only h1 and h2. | 2027-01-09 |
| CVE-2026-124709 | kanakku/caddy-web image, Alpine 3.24.4 base: libcrypto3 and libssl3 3.5.9-r0. OpenSSL denial of service through a memory leak in QUIC stream handling. Trivy severity HIGH. Fixed in 3.5.9-r2. | owner | Pending owner approval. The pinned caddy:2 digest is still the newest and ships 3.5.9-r0 (checked 2026-12-10). Removed by a caddy:2 base that ships OpenSSL 3.5.9-r2 or later, or by an apk upgrade in the runtime stage. | Low. Same as CVE-2026-107494: Caddy does not use libssl, and no QUIC server runs in the image. | 2027-01-09 |
| CVE-2026-78661 | kanakku/caddy-web image, usr/bin/caddy: golang.org/x/net v0.60.0 built into the Caddy binary. Denial of service through crafted HTML input in x/net/html. Trivy severity HIGH. Fixed in x/net 0.62.0. | owner | Pending owner approval. The Caddy binary comes from the pinned caddy:2 base, which is still the newest (checked 2026-12-10). Removed by a caddy:2 release built with x/net 0.62.0 or later, or by a custom build of Caddy. | Low, for the owner to confirm. The attack needs HTML parsed by x/net/html. The Caddyfile uses no templates, response-rewrite, or other HTML-processing directive: it serves a static bundle and proxies to the API. | 2027-03-10 |
| CVE-2025-47273 | kanakku/api image, python:3.14-slim base: Trivy reports setuptools 70.3.0, read from the vendored-package list of pip 26.3. Path traversal in setuptools PackageIndex. Trivy severity HIGH. Fixed in setuptools 78.1.1. | owner | Pending owner approval. The pinned python:3.14-slim digest is still the newest (checked 2026-12-10), and its pip vendors setuptools 70.3.0. Removed by a python:3.14-slim base whose pip vendors setuptools 78.1.1 or later, or by removing pip from the runtime stage of infra/images/python-base/Dockerfile. | Very low. No setuptools package is installed in the image. pip vendors only pkg_resources, and the vulnerable PackageIndex code is not in the image. The API never runs pip. | 2027-03-10 |
