"""Import-boundary checks that import-linter contracts cannot express.

See ARCHITECTURE 6.3 and SECURITY SR-18.
"""

import ast
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import Final

import grimp

# SR-18 modules that the import-linter contract cannot name (see test_outbound_http.py).
RAW_HTTP_MODULES: Final[tuple[str, ...]] = ("urllib.request", "http.client", "aiohttp")


def _owning_module(name: str, prefix: str) -> str | None:
    """Return the business module that contains `name`, or None outside `prefix`."""
    if not name.startswith(prefix):
        return None
    return name[len(prefix) :].split(".", 1)[0]


def find_cross_module_violations(
    graph: grimp.ImportGraph, *, modules_root: str = "kanakku.modules"
) -> list[str]:
    """Return "<importer> -> <imported>" for each cross-module import that skips public.

    ARCHITECTURE 6.3 rule 3: a module imports another module only through
    `<module>.public`.
    """
    prefix = f"{modules_root}."
    violations: list[str] = []
    for importer in graph.modules:
        source = _owning_module(importer, prefix)
        if source is None:
            continue
        for imported in graph.find_modules_directly_imported_by(importer):
            target = _owning_module(imported, prefix)
            if target is None or target == source:
                continue
            public = f"{prefix}{target}.public"
            if imported == public or imported.startswith(f"{public}."):
                continue
            violations.append(f"{importer} -> {imported}")
    return sorted(violations)


def _module_name(package_dir: Path, path: Path) -> str:
    parts = path.relative_to(package_dir.parent).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _absolute_imports(tree: ast.Module) -> Iterator[str]:
    """Yield each module an absolute import may load.

    `from x import name` yields both `x` and `x.name`, because `name` may be a
    submodule.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def find_forbidden_imports(package_dir: Path, forbidden: Collection[str]) -> list[str]:
    """Return "<module> -> <forbidden>" for each module under `package_dir` that
    imports a forbidden module or one of its submodules, in any import form."""
    violations: set[str] = set()
    for path in sorted(package_dir.rglob("*.py")):
        module = _module_name(package_dir, path)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for imported in _absolute_imports(tree):
            for name in forbidden:
                if imported == name or imported.startswith(f"{name}."):
                    violations.add(f"{module} -> {name}")
    return sorted(violations)
