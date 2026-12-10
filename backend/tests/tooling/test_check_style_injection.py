"""Tests for check_style_injection.py and `make check-style-injection` (SR-24).

The production CSP has no `style-src` and no nonce, so the browser blocks every
`<style>` element that a script adds. The check reads a built bundle and fails when
the bundle can add one. The samples below are the forms found in the real production
bundle, in the minified style that Vite writes, so a change to the check shows up
here first.
"""

import os
import stat
import subprocess
import sys
from pathlib import Path

import check_style_injection as check
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]

# sonner 2.0.8 as shipped: __insertCSS, minified by Vite (ADR 0001).
SONNER_INJECTION = (
    "function xs(e){if(!e||typeof document>`u`)return;"
    "let t=document.head||document.getElementsByTagName(`head`)[0],"
    "n=document.createElement(`style`);n.type=`text/css`,t.appendChild(n),"
    "n.styleSheet?n.styleSheet.cssText=e:n.appendChild(document.createTextNode(e))}"
)
# react-style-singleton 2.2.3 as shipped, used by react-remove-scroll (Radix modals).
SINGLETON_INJECTION = (
    "function ja(){if(!document)return null;var e=document.createElement(`style`);"
    "e.type=`text/css`;var t=Aa();return t&&e.setAttribute(`nonce`,t),e}"
)
# react-dom 19 creates this <style> only for a `<style href precedence>` element. It
# is in every React 19 bundle and the app renders no such element, so the allowlist
# names it, for exactly one place. This is the form in the production bundle of
# eab6782, with the props that react-dom rewrites just before the call.
REACT_DOM_HOISTABLE_STYLE = (
    'var a=E({},n,{"data-href":n.href,"data-precedence":n.precedence,'
    "href:null,precedence:null});"
    "return r=(e.ownerDocument||e).createElement(`style`),Ut(r),np(r,`style`,a),"
    "Vm(r,n.precedence,e),t.instance=r;case`stylesheet`:"
)
# The idiom that libraries use for iframes and shadow roots. It has the same call, but
# not react-dom's neighbours.
COPIED_IDIOM = "(n.ownerDocument||document).createElement(`style`)"
SONNER_MARKER = "`data-sonner-toaster`"
SONNER_RULES = "[data-sonner-toaster]{position:fixed;width:var(--width)}"


def _dist(
    tmp_path: Path,
    js: str = "console.log(`ok`);",
    *,
    react: bool = True,
    css: str | None = "body{margin:0}",
    html: str | None = "<!doctype html><div id=root></div>",
    name: str = "dist",
) -> Path:
    """Write a build directory. Like a real bundle, it holds react-dom's code once."""
    dist = tmp_path / name
    (dist / "assets").mkdir(parents=True)
    if html is not None:
        (dist / "index.html").write_text(html, encoding="utf-8")
    script = (REACT_DOM_HOISTABLE_STYLE if react else "") + js
    (dist / "assets" / "index-abc123.js").write_text(script, encoding="utf-8")
    if css is not None:
        (dist / "assets" / "index-abc123.css").write_text(css, encoding="utf-8")
    return dist


def _run(dist: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    status = check.main([str(dist)])
    captured = capsys.readouterr()
    return status, captured.err + captured.out


# --- a clean bundle and the forbidden forms ---


def test_a_clean_bundle_passes(tmp_path, capsys):
    status, output = _run(_dist(tmp_path), capsys)

    assert status == 0, output


@pytest.mark.parametrize(
    ("rule", "js"),
    [
        ("insert-css", "function __insertCSS(code){}"),
        ("style-element", SONNER_INJECTION),
        ("style-element", SINGLETON_INJECTION),
        ("style-element", 'var s=document.createElement("style");'),
        ("style-element", "var s=document.createElement('style');"),
        ("style-element", "var s=document.createElement(`style`);"),
        # A JSX `<style>` compiles to a jsx call. Radix ScrollArea renders one.
        (
            "style-element",
            "return(0,Y.jsx)(`style`,{dangerouslySetInnerHTML:{__html:css}})",
        ),
        (
            "style-element",
            "var s=document.createElementNS(`http://www.w3.org/1999/xhtml`,`style`)",
        ),
        ("style-element", "return u.createElement(`style`,{children:css})"),
        ("style-markup", 'el.innerHTML="<style>body{}</style>";'),
        ("style-attribute", 'el.setAttribute("style","color:red");'),
        ("style-attribute", "el.setAttribute(`style`,css)"),
    ],
)
def test_a_runtime_style_element_fails(tmp_path, capsys, rule, js):
    status, output = _run(_dist(tmp_path, js), capsys)

    assert status == 1
    assert rule in output
    assert "index-abc123.js" in output


def test_reading_or_removing_a_style_attribute_is_not_a_style_element(tmp_path, capsys):
    """react-dom has these calls, and they create nothing."""
    js = (
        "n.getAttribute(`style`)===``&&n.removeAttribute(`style`);"
        "e.querySelector(`style`)"
    )

    status, output = _run(_dist(tmp_path, js), capsys)

    assert status == 0, output


def test_the_report_is_short_even_when_the_bundle_is_one_long_line(tmp_path, capsys):
    padding = "a=1;" * 50_000
    status, output = _run(_dist(tmp_path, padding + SONNER_INJECTION + padding), capsys)

    assert status == 1
    assert len(output) < 2_000


@pytest.mark.parametrize("suffix", [".js", ".mjs", ".cjs"])
def test_every_script_file_is_scanned(tmp_path, capsys, suffix):
    dist = _dist(tmp_path)
    (dist / "assets" / f"chunk{suffix}").write_text(SONNER_INJECTION, encoding="utf-8")

    status, output = _run(dist, capsys)

    assert status == 1
    assert f"chunk{suffix}" in output


def test_a_style_element_in_the_html_fails(tmp_path, capsys):
    html = "<!doctype html><style>body{color:red}</style><div id=root></div>"

    status, output = _run(_dist(tmp_path, html=html), capsys)

    assert status == 1
    assert "style-markup" in output
    assert "index.html" in output


def test_a_style_attribute_in_the_html_fails(tmp_path, capsys):
    html = '<!doctype html><div id=root style="color:red"></div>'

    status, output = _run(_dist(tmp_path, html=html), capsys)

    assert status == 1
    assert "style-attribute" in output


# --- the allowlist ---


def test_the_react_dom_hoistable_style_is_allowed(tmp_path, capsys):
    status, output = _run(_dist(tmp_path, ""), capsys)

    assert status == 0, output
    assert "react-dom-hoistable-style x1" in output


def test_the_allowlist_is_not_a_blanket_for_style_elements(tmp_path, capsys):
    """A known injector in the same file does not hide an unknown one."""
    js = SONNER_INJECTION + SINGLETON_INJECTION

    status, output = _run(_dist(tmp_path, js), capsys)

    assert status == 1
    finding_lines = [line for line in output.splitlines() if line.startswith("  ")]
    assert len(finding_lines) == 2


def test_the_allowlist_does_not_cover_a_hit_that_only_looks_like_the_allowed_form(
    tmp_path, capsys
):
    js = "(e.ownerDocument||e).createElement(`div`);" + SINGLETON_INJECTION

    status, _output = _run(_dist(tmp_path, js), capsys)

    assert status == 1


def test_the_allowlist_does_not_cover_the_copied_idiom(tmp_path, capsys):
    """A library that copies react-dom's call is a new injector, not the audited one."""
    status, output = _run(_dist(tmp_path, COPIED_IDIOM), capsys)

    assert status == 1
    assert "style-element" in output
    assert "ownerDocument||document" in output


def test_a_second_hit_of_an_allowance_fails_and_names_the_counts(tmp_path, capsys):
    """Two hits of react-dom's form: one of them may be a new injector."""
    status, output = _run(_dist(tmp_path, REACT_DOM_HOISTABLE_STYLE), capsys)

    assert status == 1
    assert "allowance-count" in output
    assert "react-dom-hoistable-style" in output
    assert "expected 1" in output
    assert "found 2" in output


def test_the_hits_of_an_allowance_are_counted_over_the_whole_bundle(tmp_path, capsys):
    dist = _dist(tmp_path, "")
    other = dist / "assets" / "chunk.js"
    other.write_text(REACT_DOM_HOISTABLE_STYLE, encoding="utf-8")

    status, output = _run(dist, capsys)

    assert status == 1
    assert "found 2" in output
    assert "chunk.js" in output


def test_an_allowance_with_no_hit_is_stale_and_fails(tmp_path, capsys):
    """If a React upgrade moves the code, the entry must be audited again."""
    status, output = _run(_dist(tmp_path, "x(1);", react=False), capsys)

    assert status == 1
    assert "allowance-count" in output
    assert "react-dom-hoistable-style" in output
    assert "expected 1" in output
    assert "found 0" in output
    assert "stale" in output


def test_every_allowance_names_a_rule_gives_a_reason_and_a_count():
    rules = {rule.name for rule in check.FORBIDDEN}

    assert check.ALLOWED
    assert len({allowance.name for allowance in check.ALLOWED}) == len(check.ALLOWED)
    for allowance in check.ALLOWED:
        assert allowance.rule in rules
        assert len(allowance.reason) > 40, allowance.name
        assert allowance.expected >= 1, allowance.name


def test_the_allowlist_holds_only_the_one_reported_injector():
    """Adding an entry is a decision: update the ADR and the audit, then this test."""
    entries = [(allowance.name, allowance.expected) for allowance in check.ALLOWED]

    assert entries == [("react-dom-hoistable-style", 1)]


# --- sonner's stylesheet ---


def test_sonner_in_the_bundle_needs_its_rules_in_the_css(tmp_path, capsys):
    """Without the CSS import the toasts are unstyled, and nothing else would notice."""
    dist = _dist(tmp_path, f"x({SONNER_MARKER});", css="body{margin:0}")

    status, output = _run(dist, capsys)

    assert status == 1
    assert "sonner-css-missing" in output


def test_sonner_with_its_rules_in_the_css_passes(tmp_path, capsys):
    dist = _dist(tmp_path, f"x({SONNER_MARKER});", css=SONNER_RULES)

    status, output = _run(dist, capsys)

    assert status == 0, output


def test_sonner_with_no_css_file_at_all_fails(tmp_path, capsys):
    dist = _dist(tmp_path, f"x({SONNER_MARKER});", css=None)

    status, _output = _run(dist, capsys)

    assert status == 1


def test_a_bundle_without_sonner_needs_no_sonner_css(tmp_path, capsys):
    status, output = _run(_dist(tmp_path, "x(1);", css="body{margin:0}"), capsys)

    assert status == 0, output


# --- fail closed ---


def test_a_missing_dist_is_an_error(tmp_path, capsys):
    status, output = _run(tmp_path / "no-such-dist", capsys)

    assert status == 2
    assert "index.html" in output


def test_an_empty_dist_is_an_error(tmp_path, capsys):
    dist = tmp_path / "dist"
    dist.mkdir()

    status, _output = _run(dist, capsys)

    assert status == 2


def test_a_dist_without_index_html_is_an_error(tmp_path, capsys):
    status, output = _run(_dist(tmp_path, html=None), capsys)

    assert status == 2
    assert "index.html" in output


def test_a_dist_without_scripts_is_an_error(tmp_path, capsys):
    dist = _dist(tmp_path)
    (dist / "assets" / "index-abc123.js").unlink()

    status, output = _run(dist, capsys)

    assert status == 2
    assert "script" in output


def test_a_script_that_cannot_be_read_is_an_error(tmp_path, capsys):
    dist = _dist(tmp_path)
    (dist / "assets" / "index-abc123.js").chmod(0)
    if os.access(dist / "assets" / "index-abc123.js", os.R_OK):
        pytest.skip("the tests run as a user who can read any file")

    status, _output = _run(dist, capsys)

    assert status == 2


def test_the_command_needs_exactly_one_directory(capsys):
    with pytest.raises(SystemExit) as raised:
        check.main([])

    assert raised.value.code == 2
    capsys.readouterr()


# --- make check-style-injection ---


def _stand_in(path: Path, status: int) -> Path:
    log = path.with_suffix(".log")
    path.write_text(f'#!/bin/sh\necho "$*" >> {log}\nexit {status}\n', encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _calls(stand_in: Path) -> list[str]:
    log = stand_in.with_suffix(".log")
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _make_check(tmp_path: Path, dist: Path, build_status: int = 0):
    """Run the target with stand-ins for pnpm and `uv run` (this interpreter)."""
    pnpm = _stand_in(tmp_path / "pnpm", build_status)
    uv = tmp_path / "uv"
    # The recipe runs `$(UV_RUN) python script dist`, and `uv run --directory backend`
    # starts in backend/. The stand-in does the same and drops `python`.
    uv.write_text(
        f'#!/bin/sh\ncd {REPO_ROOT / "backend"}\nshift\nexec {sys.executable} "$@"\n',
        encoding="utf-8",
    )
    uv.chmod(uv.stat().st_mode | stat.S_IXUSR)
    result = subprocess.run(  # noqa: S603 - fixed executable, arguments from the tests
        [  # noqa: S607
            "make",
            "--no-print-directory",
            "-C",
            str(REPO_ROOT),
            "check-style-injection",
            f"PNPM_WEB={pnpm}",
            f"UV_RUN={uv}",
            f"WEB_DIST={dist}",
        ],
        env={key: value for key, value in os.environ.items() if key != "MAKEFLAGS"},
        capture_output=True,
        text=True,
        check=False,
    )
    return result, pnpm


def test_the_target_builds_then_passes_a_clean_bundle(tmp_path):
    result, pnpm = _make_check(tmp_path, _dist(tmp_path))

    assert result.returncode == 0, result.stderr
    assert _calls(pnpm) == ["build"]


def test_the_target_fails_when_the_bundle_injects_a_style_element(tmp_path):
    result, _pnpm = _make_check(tmp_path, _dist(tmp_path, SONNER_INJECTION))

    assert result.returncode != 0
    assert "style-element" in result.stderr + result.stdout


def test_the_target_fails_when_the_build_fails(tmp_path):
    result, _pnpm = _make_check(tmp_path, _dist(tmp_path), build_status=1)

    assert result.returncode != 0


def test_the_target_does_not_run_the_check_when_the_build_fails(tmp_path):
    """A stale dist from an earlier build must not make a failed build look clean."""
    result, _pnpm = _make_check(tmp_path, _dist(tmp_path), build_status=1)

    assert result.returncode != 0
    assert "no runtime" not in result.stdout


def test_the_target_fails_when_the_build_wrote_nothing(tmp_path):
    result, _pnpm = _make_check(tmp_path, tmp_path / "no-such-dist")

    assert result.returncode != 0
    assert "index.html" in result.stderr + result.stdout
