"""SR-01: only session validation mints a `Principal` (ARCHITECTURE 7.8).

`Principal._from_session` may be used only in `platform/security/session.py` (Task 17).
`Principal.for_job` arrives in M2. No other module calls `Principal(...)` or touches
the private `_MINT` sentinel. Tests build principals through `tests/factories`, which
this scan does not cover.

The scan reads the syntax tree, so it also catches an aliased import, a call through
the module, and `getattr(Principal, "_from_session")`.

The owner context itself, the setting `app.owner_id`, is written only by the unit of
work in `platform/db/uow.py`, from its principal. No other SQL text sets or resets it.
"""

import ast
import re
from pathlib import Path
from typing import Final

import kanakku

UOW_MODULE: Final = "platform/db/uow.py"
OWNER_CONTEXT_WRITE: Final = re.compile(
    r"set_config\s*\(\s*'app\.owner_id'"
    r"|\b(?:set(?:\s+local|\s+session)?|reset)\s+app\.owner_id\b",
    re.IGNORECASE,
)
DEFINED_IN: Final = "platform/security/principal.py"
SESSION_MINTER: Final = "platform/security/session.py"
SESSION_MINT: Final = "_from_session"
PRIVATE_NAMES: Final = frozenset({SESSION_MINT, "_MINT"})
CLASS_NAME: Final = "Principal"
CALL_FORM: Final = "Principal()"


def _class_aliases(tree: ast.Module) -> set[str]:
    """The local names bound to `Principal` by `from ... import Principal [as X]`."""
    return {CLASS_NAME} | {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name == CLASS_NAME
    }


def _mint_form(node: ast.AST, aliases: set[str]) -> str | None:
    """The way `node` mints a Principal, or None."""
    match node:
        case ast.Call(func=ast.Name(id=name)) if name in aliases:
            return CALL_FORM
        case ast.Call(func=ast.Attribute(attr="Principal")):
            return CALL_FORM
        # A string constant catches getattr(Principal, "_from_session").
        case (
            ast.Attribute(attr=name)
            | ast.Name(id=name)
            | ast.alias(name=name)
            | ast.Constant(value=str(name))
        ) if name in PRIVATE_NAMES:
            return name
    return None


def find_principal_mints(package: Path) -> list[str]:
    """Return "<path>:<line> <form>" for each mint outside principal.py."""
    found: list[str] = []
    for path in sorted(package.rglob("*.py")):
        relative = path.relative_to(package).as_posix()
        if relative == DEFINED_IN:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        aliases = _class_aliases(tree)
        for node in ast.walk(tree):
            form = _mint_form(node, aliases)
            if form is None or (form == SESSION_MINT and relative == SESSION_MINTER):
                continue
            line = getattr(node, "lineno", 0)
            found.append(f"{relative}:{line} {form}")
    return sorted(found)


def find_owner_context_writes(package: Path) -> list[str]:
    """Return "<path>:<line>" for each string outside uow.py that sets app.owner_id."""
    found: list[str] = []
    for path in sorted(package.rglob("*.py")):
        relative = path.relative_to(package).as_posix()
        if relative == UOW_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found.extend(
            f"{relative}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and OWNER_CONTEXT_WRITE.search(node.value)
        )
    return found


def _write_package(root: Path, files: dict[str, str]) -> Path:
    package = root / "kanakku"
    for relative, source in files.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return package


IMPORT = "from kanakku.platform.security.principal import Principal\n"


def test_principal_mints_are_reported_in_every_form(tmp_path):
    package = _write_package(
        tmp_path,
        {
            # The defining module may do anything.
            DEFINED_IN: (
                "_MINT = object()\n"
                "class Principal:\n"
                "    @classmethod\n"
                "    def _from_session(cls, **kw):\n"
                "        return cls(**kw, _mint=_MINT)\n"
            ),
            # Session validation may mint, but not with the sentinel.
            SESSION_MINTER: (
                IMPORT
                + "p = Principal._from_session(owner_id=o, session_id=s)\n"
                + "q = Principal(_mint=Principal._MINT)\n"
            ),
            "modules/a.py": IMPORT + "p = Principal(owner_id=o)\n",
            "modules/b.py": (
                "from kanakku.platform.security.principal import Principal as P\n"
                "p = P()\n"
            ),
            "modules/c.py": (
                "from kanakku.platform.security import principal\n"
                "p = principal.Principal()\n"
            ),
            "modules/d.py": IMPORT + "p = Principal._from_session(owner_id=o)\n",
            "modules/e.py": IMPORT + "mint = Principal._from_session\n",
            "modules/f.py": IMPORT + "mint = getattr(Principal, '_from_session')\n",
            "modules/g.py": (
                "from kanakku.platform.security.principal import _MINT\nm = _MINT\n"
            ),
            # Only the real session module is exempt, not any file of that name.
            "modules/x/platform/security/session.py": (
                IMPORT + "p = Principal._from_session(owner_id=o)\n"
            ),
        },
    )
    assert find_principal_mints(package) == [
        "modules/a.py:2 Principal()",
        "modules/b.py:2 Principal()",
        "modules/c.py:2 Principal()",
        "modules/d.py:2 _from_session",
        "modules/e.py:2 _from_session",
        "modules/f.py:2 _from_session",
        "modules/g.py:1 _MINT",
        "modules/g.py:2 _MINT",
        "modules/x/platform/security/session.py:2 _from_session",
        "platform/security/session.py:3 Principal()",
        "platform/security/session.py:3 _MINT",
    ]


def test_using_a_principal_is_not_minting(tmp_path):
    package = _write_package(
        tmp_path,
        {
            "modules/ok.py": (
                IMPORT
                + "def owner(p: Principal) -> Principal | None:\n"
                + "    return p if isinstance(p, Principal) else None\n"
                + "x = p.owner_id\n"
            ),
        },
    )
    assert find_principal_mints(package) == []


def test_only_session_module_mints_principals():
    assert find_principal_mints(Path(kanakku.__file__).parent) == []


def test_owner_context_writes_are_reported(tmp_path):
    package = _write_package(
        tmp_path,
        {
            UOW_MODULE: "Q = \"SELECT set_config('app.owner_id', :o, true)\"\n",
            "modules/a.py": "Q = \"select set_config( 'app.owner_id', :o, true)\"\n",
            "modules/b.py": "Q = \"SET LOCAL app.owner_id = 'x'\"\n",
            "modules/c.py": 'X = 1\nQ = "set app.owner_id to default"\n',
            "modules/d.py": 'Q = "reset  app.owner_id"\n',
            "modules/e.py": 'Q = "SET SESSION app.owner_id = " + v\n',
            # Reading the setting, as RLS policies do, is not a write.
            "modules/ok.py": (
                "P = \"owner_id = current_setting('app.owner_id', true)::uuid\"\n"
            ),
        },
    )
    assert find_owner_context_writes(package) == [
        "modules/a.py:1",
        "modules/b.py:1",
        "modules/c.py:2",
        "modules/d.py:1",
        "modules/e.py:1",
    ]


def test_only_the_unit_of_work_sets_the_owner_context():
    assert find_owner_context_writes(Path(kanakku.__file__).parent) == []
