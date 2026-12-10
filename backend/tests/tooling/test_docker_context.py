"""Tests that the caddy-web image build sees the pnpm patches (ADR 0001).

`pnpm install --frozen-lockfile` reads `patchedDependencies` from pnpm-workspace.yaml
and stops with ERR_PNPM_PATCH_NOT_FOUND when a patch file is missing. The Dockerfile
copies only some files before it installs, so a patch directory that is not copied
breaks `make build`, `make scan` and the CI `e2e` job. These tests need no Docker: they
read the workspace file, the Dockerfile and `.dockerignore` as text, as
test_ci_workflow.py does for the workflow.
"""

import re
from pathlib import Path, PurePosixPath

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = REPO_ROOT / "pnpm-workspace.yaml"
DOCKERFILE = REPO_ROOT / "infra" / "images" / "caddy-web" / "Dockerfile"
DOCKERIGNORE = REPO_ROOT / ".dockerignore"


def patch_files(workspace_text: str) -> list[str]:
    """Return the patch paths in the `patchedDependencies` block, as written."""
    paths: list[str] = []
    in_block = False
    for line in workspace_text.splitlines():
        if re.fullmatch(r"patchedDependencies:\s*", line):
            in_block = True
        elif in_block and re.match(r"\s+\S", line):
            entry = re.fullmatch(
                r"\s+(?:\"[^\"]+\"|'[^']+'|[^:\s][^:]*?):\s+(.+?)\s*", line
            )
            assert entry, f"cannot read the patchedDependencies line: {line!r}"
            paths.append(entry.group(1).strip("\"'"))
        elif in_block and line.strip() and not line.lstrip().startswith("#"):
            in_block = False
    return paths


def _instructions(dockerfile_text: str) -> list[str]:
    """Return the Dockerfile instructions with continuation lines joined."""
    instructions: list[str] = []
    pending = ""
    for raw in dockerfile_text.splitlines():
        line = raw.strip()
        if not pending and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            pending += line[:-1].strip() + " "
            continue
        instructions.append((pending + line).strip())
        pending = ""
    return instructions


def copied_before_install(dockerfile_text: str, directory: str) -> bool:
    """Say whether a COPY of `directory` comes before the first `pnpm install`."""
    for instruction in _instructions(dockerfile_text):
        if re.match(r"RUN\s.*\bpnpm install\b", instruction):
            return False
        words = instruction.split()
        if words[0].upper() != "COPY":
            continue
        args = [word for word in words[1:] if not word.startswith("--")]
        sources = args[:-1]
        if any(
            source.removeprefix("./").rstrip("/") == directory for source in sources
        ):
            return True
    return False


def _ignore_regex(pattern: str) -> re.Pattern[str]:
    """Translate one .dockerignore pattern: `*` and `?` stay in a path segment."""
    out = ""
    index = 0
    pattern = pattern.strip("/")
    while index < len(pattern):
        if pattern.startswith("**/", index):
            out += "(?:.*/)?"
            index += 3
        elif pattern.startswith("**", index):
            out += ".*"
            index += 2
        elif pattern[index] == "*":
            out += "[^/]*"
            index += 1
        elif pattern[index] == "?":
            out += "[^/]"
            index += 1
        else:
            out += re.escape(pattern[index])
            index += 1
    return re.compile(out)


def is_ignored(dockerignore_text: str, path: str) -> bool:
    """Say whether `.dockerignore` keeps `path` out of the build context.

    A pattern matches a path or any parent directory of it, and the last matching
    pattern wins, so a `!` line can bring a path back.
    """
    parts = PurePosixPath(path).parts
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    ignored = False
    for raw in dockerignore_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        regex = _ignore_regex(line.removeprefix("!"))
        if any(regex.fullmatch(prefix) for prefix in prefixes):
            ignored = not negated
    return ignored


# --- the helpers themselves, so the real checks cannot pass by accident ---


def test_patch_files_reads_the_block_and_stops_at_the_next_key():
    text = (
        "packages:\n  - apps/*\n"
        "patchedDependencies:\n"
        "  sonner@2.0.8: patches/sonner@2.0.8.patch\n"
        '  "@scope/pkg@1.0.0": "patches/scope.patch"\n'
        "# a comment\n"
        "overrides:\n  other: 1\n"
    )

    assert patch_files(text) == ["patches/sonner@2.0.8.patch", "patches/scope.patch"]


def test_copied_before_install_needs_the_copy_ahead_of_the_install():
    good = "FROM x\nCOPY package.json ./\nCOPY patches ./patches\nRUN pnpm install\n"
    late = "FROM x\nCOPY package.json ./\nRUN pnpm install\nCOPY patches ./patches\n"
    missing = "FROM x\nCOPY package.json ./\nRUN pnpm install --frozen-lockfile\n"
    other_stage = "FROM x\nCOPY --from=web /patches ./patches\nRUN pnpm install\n"
    folded = "FROM x\nCOPY package.json \\\n  patches ./\nRUN pnpm install\n"

    assert copied_before_install(good, "patches")
    assert not copied_before_install(late, "patches")
    assert not copied_before_install(missing, "patches")
    assert copied_before_install(other_stage, "patches") is False
    assert copied_before_install(folded, "patches")


@pytest.mark.parametrize(
    ("ignore", "path", "ignored"),
    [
        ("patches\n", "patches/a.patch", True),
        ("/patches/\n", "patches/a.patch", True),
        ("**/*.patch\n", "patches/a.patch", True),
        ("*.patch\n", "patches/a.patch", False),
        ("patches/*.patch\n", "patches/a.patch", True),
        ("patches\n!patches/a.patch\n", "patches/a.patch", False),
        ("documents\ninfra/scripts\n", "patches/a.patch", False),
        ("# patches\n", "patches/a.patch", False),
    ],
)
def test_is_ignored_follows_the_dockerignore_rules(ignore, path, ignored):
    assert is_ignored(ignore, path) is ignored


# --- the real files ---


def test_the_repository_patches_some_dependencies():
    """ADR 0001 relies on the patches, so removing them is a decision for the ADR."""
    assert patch_files(WORKSPACE.read_text(encoding="utf-8"))


def test_every_patch_file_exists():
    for path in patch_files(WORKSPACE.read_text(encoding="utf-8")):
        assert (REPO_ROOT / path).is_file(), path


def test_the_caddy_web_build_copies_the_patches_before_it_installs():
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    directories = {
        PurePosixPath(path).parts[0]
        for path in patch_files(WORKSPACE.read_text(encoding="utf-8"))
    }

    assert directories
    for directory in sorted(directories):
        assert copied_before_install(dockerfile, directory), (
            f"{DOCKERFILE.name} must COPY {directory} before `pnpm install`, "
            "or the install fails with ERR_PNPM_PATCH_NOT_FOUND"
        )


def test_dockerignore_keeps_the_patches_in_the_build_context():
    ignore = DOCKERIGNORE.read_text(encoding="utf-8")
    for path in patch_files(WORKSPACE.read_text(encoding="utf-8")):
        assert not is_ignored(ignore, path), path
        assert not is_ignored(ignore, PurePosixPath(path).parts[0]), path
