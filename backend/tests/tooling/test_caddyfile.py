"""Tests for infra/caddy/Caddyfile and Caddyfile.dev, read as text.

The production headers must be exactly the Global Constraints values (SR-24). The CSP
stays strict: no `style-src`, no `unsafe-inline` (ADR 0001, owner decision of
2026-12-10). A change here needs the owner. The caddy health check of the Compose
stack calls `/healthz`, so both files must answer it without the API or the bundle.
The e2e header test checks the same values on live responses.
"""

import re
from pathlib import Path

import pytest

CADDY_DIR = Path(__file__).resolve().parents[3] / "infra" / "caddy"
PRODUCTION = CADDY_DIR / "Caddyfile"
DEVELOPMENT = CADDY_DIR / "Caddyfile.dev"

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; connect-src 'self'; "
        "img-src 'self' blob: data:; media-src 'self' blob:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "microphone=(self), camera=(self), geolocation=()",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}


def _header_block(path: Path) -> list[str]:
    """Return the lines of the first `header {` block of the main site."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "header {")
    end = next(i for i in range(start, len(lines)) if lines[i].strip() == "}")
    return [line.strip() for line in lines[start + 1 : end]]


def _headers(path: Path) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in _header_block(path):
        match = re.fullmatch(r'([A-Za-z-]+) "([^"]*)"', line)
        if match:
            headers[match.group(1)] = match.group(2)
    return headers


def test_production_headers_are_the_global_constraints_values():
    assert _headers(PRODUCTION) == SECURITY_HEADERS


def test_production_removes_the_server_headers():
    assert {"-Server", "-Via"} <= set(_header_block(PRODUCTION))


def test_development_differs_from_production_only_in_the_csp():
    development = _headers(DEVELOPMENT)
    production = _headers(PRODUCTION)

    del development["Content-Security-Policy"]
    del production["Content-Security-Policy"]
    assert development == production


@pytest.mark.parametrize("path", [PRODUCTION, DEVELOPMENT], ids=lambda p: p.name)
def test_answers_the_health_check(path):
    text = path.read_text(encoding="utf-8")

    assert re.search(r'handle /healthz \{\s*respond "ok" 200\s*\}', text)
