"""Fail if the production web bundle can add a <style> element at runtime (SR-24).

Usage: python3 infra/scripts/check_style_injection.py DIST

DIST is the directory that `vite build` wrote (apps/web/dist). The
Content-Security-Policy that Caddy sends has no `style-src` and no nonce, so the
browser blocks every <style> element that a script adds, and every `style="..."`
attribute that is parsed from markup or set with setAttribute. Setting a property
through the CSSOM (`el.style.x = ...`) and a constructable stylesheet in
`document.adoptedStyleSheets` are not blocked.

The check scans the built JavaScript and HTML for the forms that add a <style>
element (FORBIDDEN). A hit passes only when it lies inside a match of an ALLOWED
entry. Every allowed entry is a known injector that the audit in ADR 0001 reported,
with the reason it is acceptable and the number of places the audit found it. Anything
else fails, so a library that starts to inject a style element, or an upgrade that
brings back an old injection (sonner, react-style-singleton), turns the check red. An
entry must match exactly its audited count. More hits could be a new injector that
hides behind the entry. Fewer hits mean the entry is stale, so the audit is due again.

It also checks the other half of the sonner fix. sonner no longer injects its rules,
so when the bundle contains sonner, the built CSS must contain sonner's rules. If the
CSS import is dropped, the toasts are unstyled and no CSP report says so.

Exit status: 0 when the bundle is clean, 1 when a forbidden form is found, 2 when the
check could not run (no dist, no index.html, no script, an unreadable file). The
check fails closed: a failed or missing build can never pass as a clean one.
Standard library only.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

SCRIPT_SUFFIXES = frozenset({".js", ".mjs", ".cjs"})
HTML_SUFFIXES = frozenset({".html", ".htm"})
CSS_SUFFIXES = frozenset({".css"})
READ_SUFFIXES = SCRIPT_SUFFIXES | HTML_SUFFIXES | CSS_SUFFIXES

# What sonner writes into its own markup. It is in the bundle exactly when sonner is.
SONNER_MARKER = "data-sonner-toaster"
SONNER_RULE = "sonner-css-missing"
# The rule name of a finding about the number of hits of an allowance.
COUNT_RULE = "allowance-count"
COUNT_WHY = (
    "an allowance matched a different number of places than the audit reported: "
    "more may hide a new injector, fewer mean the entry is stale. Audit again, then "
    "update ALLOWED and ADR 0001"
)

# How much of a bundle line a finding shows. A bundle is one long line, so a finding
# never prints the whole line.
SNIPPET_BEFORE = 40
SNIPPET_AFTER = 60


class CheckError(Exception):
    """The check could not run, so it can say nothing about the bundle."""


@dataclass(frozen=True)
class Rule:
    """A form that adds a <style> element or a blocked `style` attribute."""

    name: str
    pattern: re.Pattern[str]
    why: str
    html_only: bool = False


@dataclass(frozen=True)
class Allowance:
    """A known injector. A hit of `rule` inside a match of `context` is allowed.

    `expected` is the number of hits in a whole bundle that the audit reported. The
    check fails when the bundle has more or fewer.
    """

    name: str
    rule: str
    context: re.Pattern[str]
    expected: int
    reason: str


@dataclass(frozen=True)
class Finding:
    path: str
    rule: str
    snippet: str


_QUOTE = r"""["'`]"""

# A <style> element is created by `createElement("style")`, by
# `createElementNS(ns, "style")`, or by a JSX call: `jsx("style", ...)` (jsxs and
# jsxDEV too; Radix ScrollArea renders one). A minifier keeps these names, because
# React reaches them as properties (`React.createElement`, `(0, runtime.jsx)`). The
# callee is named because `getAttribute("style")` and `removeAttribute("style")` are
# in react-dom and are harmless. A library that imports one of these under another
# name is not seen here: the end-to-end CSP test catches that at runtime.
_CREATE_STYLE = (
    r"(?:\b(?:createElement|jsx|jsxs|jsxDEV)\)?\(\s*"
    r"|\bcreateElementNS\(\s*[^,()]+,\s*)"
    rf"({_QUOTE})style\1"
)

FORBIDDEN = (
    Rule(
        "insert-css",
        re.compile(r"__insertCSS"),
        "sonner's runtime stylesheet injection (ADR 0001); the pnpm patch removes it",
    ),
    Rule(
        "style-element",
        re.compile(_CREATE_STYLE),
        "a call that creates a <style> element: createElement('style') or jsx('style')",
    ),
    Rule(
        "style-markup",
        re.compile(r"<style\b", re.IGNORECASE),
        "a <style> tag in a script or an HTML file",
    ),
    Rule(
        "style-attribute",
        re.compile(rf"setAttribute\(\s*({_QUOTE})style\1"),
        "a style attribute set with setAttribute, which style-src-attr blocks",
    ),
    Rule(
        "style-attribute-markup",
        re.compile(r"<[a-z][^<>]*\sstyle\s*=", re.IGNORECASE),
        "a style attribute in an HTML file, which style-src-attr blocks",
        html_only=True,
    ),
)

# The allowlist. It is explicit on purpose. Add an entry only after the audit in ADR
# 0001 names the injector, the feature that triggers it, and why it is acceptable. The
# check then goes green only for the cases that were reported.
ALLOWED = (
    Allowance(
        name="react-dom-hoistable-style",
        rule="style-element",
        # The anchor is react-dom's own code just before the call: the props that it
        # rewrites for a hoistable style (`href:null,precedence:null`). A library that
        # only copies the `(x.ownerDocument||y).createElement("style")` idiom is not
        # matched. If a React upgrade changes this shape, the entry matches nothing, the
        # count check fails, and the audit is done again.
        context=re.compile(
            r"precedence\s*:\s*null[^;]{0,6};\s*return\s+[\w$]+\s*=\s*"
            r"\(\s*[\w$]+\.ownerDocument\s*\|\|\s*[\w$]+\s*\)\s*"
            rf"\.createElement\(\s*({_QUOTE})style\1\s*\)"
        ),
        # Counted in the production bundle of eab6782 and in a full-surface bundle with
        # sonner and a Radix Dialog: one place, in react-dom.
        expected=1,
        reason=(
            "react-dom 19 creates this <style> only for a `<style href precedence>` "
            "element that app code renders. The code is in every React 19 bundle and "
            "the app renders no such element, so it never runs. If it ever ran, the "
            "CSP would block it and the end-to-end CSP test would report it."
        ),
    ),
)


def _snippet(text: str, start: int, end: int) -> str:
    piece = text[max(0, start - SNIPPET_BEFORE) : end + SNIPPET_AFTER]
    return " ".join(piece.split())


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise CheckError(f"cannot read {path}: {error}") from error


def _allowed_by(rule: Rule, text: str) -> list[tuple[Allowance, list[range]]]:
    """Return each allowance for `rule` with the character ranges it covers."""
    return [
        (
            allowance,
            [range(m.start(), m.end()) for m in allowance.context.finditer(text)],
        )
        for allowance in ALLOWED
        if allowance.rule == rule.name
    ]


def _scan_text(
    path: str, text: str, *, html: bool
) -> tuple[list[Finding], dict[str, list[Finding]]]:
    findings: list[Finding] = []
    allowed_hits: dict[str, list[Finding]] = {}
    for rule in FORBIDDEN:
        if rule.html_only and not html:
            continue
        allowances = _allowed_by(rule, text)
        for match in rule.pattern.finditer(text):
            covered_by = next(
                (
                    allowance
                    for allowance, spans in allowances
                    if any(match.start() in span for span in spans)
                ),
                None,
            )
            snippet = _snippet(text, match.start(), match.end())
            hit = Finding(path, rule.name, snippet)
            if covered_by is not None:
                allowed_hits.setdefault(covered_by.name, []).append(hit)
            else:
                findings.append(hit)
    return findings, allowed_hits


def _count_findings(allowed_hits: dict[str, list[Finding]]) -> list[Finding]:
    """Check each allowance against the number of hits that the audit reported."""
    findings: list[Finding] = []
    for allowance in ALLOWED:
        hits = allowed_hits.get(allowance.name, [])
        found = len(hits)
        if found == allowance.expected:
            continue
        counts = f"{allowance.name}: expected {allowance.expected}, found {found}"
        if not hits:
            findings.append(
                Finding("(bundle)", COUNT_RULE, f"{counts}; the entry is stale")
            )
        for hit in hits:
            findings.append(Finding(hit.path, COUNT_RULE, f"{counts}: {hit.snippet}"))
    return findings


def scan(dist: Path) -> tuple[list[Finding], int, dict[str, int]]:
    """Scan a build directory.

    Return the findings, the number of files read, and the number of allowed hits by
    allowance name. A finding also covers an allowance with a wrong number of hits.
    """
    if not (dist / "index.html").is_file():
        raise CheckError(f"{dist}/index.html is missing, so the build wrote no bundle")
    files = sorted(path for path in dist.rglob("*") if path.is_file())
    if not any(path.suffix in SCRIPT_SUFFIXES for path in files):
        raise CheckError(f"no script file (.js, .mjs or .cjs) found in {dist}")

    findings: list[Finding] = []
    allowed_hits: dict[str, list[Finding]] = {}
    read = 0
    sonner_in = ""
    css_has_sonner = False
    for path in files:
        if path.suffix not in READ_SUFFIXES:
            continue
        text = _read(path)
        read += 1
        name = str(path.relative_to(dist))
        if path.suffix in CSS_SUFFIXES:
            css_has_sonner = css_has_sonner or SONNER_MARKER in text
            continue
        if path.suffix in SCRIPT_SUFFIXES and SONNER_MARKER in text and not sonner_in:
            sonner_in = name
        new, hits = _scan_text(name, text, html=path.suffix in HTML_SUFFIXES)
        findings.extend(new)
        for allowance_name, found in hits.items():
            allowed_hits.setdefault(allowance_name, []).extend(found)
    findings.extend(_count_findings(allowed_hits))
    if sonner_in and not css_has_sonner:
        message = (
            f"sonner is bundled but no CSS file has its rules ({SONNER_MARKER}); "
            "import sonner/dist/styles.css in shared/ui"
        )
        findings.append(Finding(sonner_in, SONNER_RULE, message))
    counts = {name: len(hits) for name, hits in allowed_hits.items()}
    return findings, read, counts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail if the production web bundle can add a <style> element."
    )
    parser.add_argument("dist", type=Path, help="the directory that `vite build` wrote")
    dist: Path = parser.parse_args(argv).dist

    try:
        findings, read, allowed_hits = scan(dist)
    except CheckError as error:
        print(f"check-style-injection: {error}", file=sys.stderr)
        return 2

    if findings:
        print(
            f"check-style-injection: the bundle in {dist} can add a <style> element "
            "at runtime. The CSP blocks it (SR-24, ADR 0001):",
            file=sys.stderr,
        )
        for finding in findings:
            line = f"  {finding.path}: {finding.rule}: {finding.snippet}"
            print(line, file=sys.stderr)
        for rule in FORBIDDEN:
            if any(finding.rule == rule.name for finding in findings):
                print(f"{rule.name}: {rule.why}", file=sys.stderr)
        if any(finding.rule == COUNT_RULE for finding in findings):
            print(f"{COUNT_RULE}: {COUNT_WHY}", file=sys.stderr)
        return 1

    allowed = ", ".join(f"{name} x{n}" for name, n in sorted(allowed_hits.items()))
    print(
        f"check-style-injection: no runtime <style> creation in {dist} "
        f"({read} files read; allowed and reported: {allowed or 'none'})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
