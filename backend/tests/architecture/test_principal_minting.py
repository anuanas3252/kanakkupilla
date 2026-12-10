"""SR-01: only session validation mints a `Principal` (ARCHITECTURE 7.8).

`Principal._from_session` may be used only in `platform/security/session.py` (Task 17).
`Principal.for_job` arrives in M2. Tests build principals through `tests/factories`.

`find_principal_mints` reads the syntax tree of every module under `src/kanakku` except
`platform/security/principal.py` and reports:
- a call of `Principal(...)`, also under an import alias or as `module.Principal(...)`;
- `Principal.__new__`, and `<anything>.__new__(Principal)`;
- `object.__setattr__` or `object.__delattr__` in a module that imports `Principal` or
  its module;
- any use of `_from_session` (outside `platform/security/session.py`) or `_MINT`, as a
  name, an attribute, an imported name, or a string such as the one in
  `getattr(Principal, "_from_session")`;
- an import of the `tests` package, and the name `principal_for_tests`.
It does not follow a principal handed in from elsewhere and then changed.

`find_owner_context_writes` guards the setting `app.owner_id`, which only
`platform/db/uow.py` may write. It reads the string literals, docstrings excepted, of
every module under `src/kanakku` (uow.py excepted) and under `backend/alembic`, where
the bodies of definer functions live, and reports:
- `set_config('app.owner_id', ...)`;
- `SET [LOCAL | SESSION] app.owner_id` and `RESET app.owner_id`, also with the name
  quoted, which covers `ALTER ROLE ... SET` too;
- in a module whose literals contain `app.owner_id`: a `set_config(` whose first
  argument is not a quoted literal (a bound or concatenated name), and any
  `func.set_config` attribute.
It does not follow a setting name that another module builds at run time.
"""

import ast
import re
from pathlib import Path
from typing import Final

import kanakku

# backend/src/kanakku/__init__.py -> backend/alembic
ALEMBIC_DIR: Final = Path(kanakku.__file__).resolve().parents[2] / "alembic"
UOW_MODULE: Final = "platform/db/uow.py"
OWNER_SETTING: Final = "app.owner_id"
# The name, bare or quoted as one identifier ("app.owner_id") or two ("app"."owner_id").
_OWNER_NAME: Final = r'"?app"?\s*\.\s*"?owner_id\b'
OWNER_CONTEXT_WRITE: Final = re.compile(
    rf"set_config\s*\(\s*'{_OWNER_NAME}"
    rf"|\b(?:set(?:\s+local|\s+session)?|reset)\s+{_OWNER_NAME}",
    re.IGNORECASE,
)
# set_config whose first argument is not a quoted literal.
UNNAMED_SET_CONFIG: Final = re.compile(r"set_config\s*\(\s*(?!')", re.IGNORECASE)

DEFINED_IN: Final = "platform/security/principal.py"
SESSION_MINTER: Final = "platform/security/session.py"
SESSION_MINT: Final = "_from_session"
PRIVATE_NAMES: Final = frozenset({SESSION_MINT, "_MINT"})
CLASS_NAME: Final = "Principal"
MODULE_NAME: Final = "principal"
CALL_FORM: Final = "Principal()"
NEW_FORM: Final = "Principal.__new__"
NEW_CALL_FORM: Final = "__new__(Principal)"
TESTS_PACKAGE: Final = "tests"
TESTS_FORM: Final = "import tests"
TEST_FACTORY: Final = "principal_for_tests"


def _class_aliases(tree: ast.Module) -> set[str]:
    """The local names bound to `Principal` by `from ... import Principal [as X]`."""
    return {CLASS_NAME} | {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name == CLASS_NAME
    }


def _imports_principal(tree: ast.Module) -> bool:
    """True if the module imports `Principal` or the module that defines it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
            names = {alias.name for alias in node.names}
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
            names = set()
        else:
            continue
        if names & {CLASS_NAME, MODULE_NAME} or any(
            module.rpartition(".")[2] == MODULE_NAME for module in modules
        ):
            return True
    return False


def _is_principal(node: ast.expr, aliases: set[str]) -> bool:
    """True if `node` names the class: an alias of it, or `<module>.Principal`."""
    match node:
        case ast.Name(id=name):
            return name in aliases
        case ast.Attribute(attr=attr):
            return attr == CLASS_NAME
    return False


def _construction_form(
    node: ast.AST, aliases: set[str], imports_principal: bool
) -> str | None:
    """A call that builds a Principal or writes its slots, or None."""
    match node:
        case ast.Call(func=func) if _is_principal(func, aliases):
            return CALL_FORM
        case ast.Call(func=ast.Attribute(attr="__new__"), args=[first, *_]) if (
            _is_principal(first, aliases)
        ):
            return NEW_CALL_FORM
        case ast.Attribute(value=value, attr="__new__") if _is_principal(
            value, aliases
        ):
            return NEW_FORM
        case ast.Call(
            func=ast.Attribute(
                value=ast.Name(id="object"),
                attr=("__setattr__" | "__delattr__") as attr,
            )
        ) if imports_principal:
            return f"object.{attr}"
    return None


def _private_form(node: ast.AST) -> str | None:
    """A use of `_from_session` or `_MINT`, or None."""
    match node:
        # A string constant catches getattr(Principal, "_from_session").
        case (
            ast.Attribute(attr=name)
            | ast.Name(id=name)
            | ast.alias(name=name)
            | ast.Constant(value=str(name))
        ) if name in PRIVATE_NAMES:
            return name
    return None


def _is_tests_module(name: str) -> bool:
    return name == TESTS_PACKAGE or name.startswith(f"{TESTS_PACKAGE}.")


def _test_code_form(node: ast.AST) -> str | None:
    """An import of the tests package or a use of `principal_for_tests`, or None."""
    match node:
        case ast.Import(names=names) if any(_is_tests_module(a.name) for a in names):
            return TESTS_FORM
        case ast.ImportFrom(module=str(module), level=0) if _is_tests_module(module):
            return TESTS_FORM
        case ast.Name(id=name) | ast.Attribute(attr=name) | ast.alias(name=name) if (
            name == TEST_FACTORY
        ):
            return TEST_FACTORY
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
        imports_principal = _imports_principal(tree)
        for node in ast.walk(tree):
            form = (
                _construction_form(node, aliases, imports_principal)
                or _private_form(node)
                or _test_code_form(node)
            )
            if form is None or (form == SESSION_MINT and relative == SESSION_MINTER):
                continue
            line = getattr(node, "lineno", 0)
            found.append(f"{relative}:{line} {form}")
    return sorted(found)


def _docstrings(tree: ast.Module) -> set[int]:
    """The ids of the docstring nodes of the module, its classes and functions."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, owners) or not node.body:
            continue
        match node.body[0]:
            case ast.Expr(value=ast.Constant(value=str()) as docstring):
                found.add(id(docstring))
    return found


def _owner_context_write_lines(tree: ast.Module) -> list[int]:
    docstrings = _docstrings(tree)
    literals = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]
    names_owner = any(OWNER_SETTING in str(node.value).lower() for node in literals)
    lines = [
        node.lineno
        for node in literals
        if OWNER_CONTEXT_WRITE.search(str(node.value))
        or (names_owner and UNNAMED_SET_CONFIG.search(str(node.value)))
    ]
    if names_owner:
        lines.extend(
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr == "set_config"
        )
    return lines


def find_owner_context_writes(root: Path) -> list[str]:
    """Return "<path>:<line>" for each write of app.owner_id outside uow.py."""
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative == UOW_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found.extend(f"{relative}:{line}" for line in _owner_context_write_lines(tree))
    return sorted(found)


def _write_package(root: Path, files: dict[str, str]) -> Path:
    package = root / "kanakku"
    for relative, source in files.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return package


IMPORT = "from kanakku.platform.security.principal import Principal\n"
NAMES_OWNER = 'K = "app.owner_id"\n'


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


def test_principal_bypasses_are_reported(tmp_path):
    package = _write_package(
        tmp_path,
        {
            # Building one without __init__.
            "modules/h.py": IMPORT + "p = Principal.__new__(cls)\n",
            "modules/i.py": (
                "from kanakku.platform.security.principal import Principal as P\n"
                "p = object.__new__(P)\n"
            ),
            "modules/j.py": (
                "from kanakku.platform.security import principal\n"
                "p = principal.Principal.__new__(principal.Principal)\n"
            ),
            # Writing its slots in a module that imports it or its module.
            "modules/k.py": IMPORT + "object.__setattr__(p, 'owner_id', o)\n",
            "modules/l.py": (
                "from kanakku.platform.security import principal\n"
                "object.__delattr__(p, 'kind')\n"
            ),
            "modules/m.py": (
                "import kanakku.platform.security.principal\n"
                "object.__setattr__(p, 'kind', 'job')\n"
            ),
            # Test code in the package.
            "modules/n.py": (
                "from tests.factories.principals import principal_for_tests\n"
                "p = principal_for_tests(o)\n"
            ),
            "modules/o.py": "import tests.factories\n",
            "modules/p.py": "from tests import factories\n",
            "modules/q.py": "mint = factories.principal_for_tests\n",
        },
    )
    assert find_principal_mints(package) == [
        "modules/h.py:2 Principal.__new__",
        "modules/i.py:2 __new__(Principal)",
        "modules/j.py:2 Principal.__new__",
        "modules/j.py:2 __new__(Principal)",
        "modules/k.py:2 object.__setattr__",
        "modules/l.py:2 object.__delattr__",
        "modules/m.py:2 object.__setattr__",
        "modules/n.py:1 import tests",
        "modules/n.py:1 principal_for_tests",
        "modules/n.py:2 principal_for_tests",
        "modules/o.py:1 import tests",
        "modules/p.py:1 import tests",
        "modules/q.py:1 principal_for_tests",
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
                + "y = object.__new__(Other)\n"
            ),
            # object.__setattr__ is fine where Principal is not imported.
            "modules/frozen.py": (
                "class Frozen:\n"
                "    def __init__(self):\n"
                "        object.__setattr__(self, 'x', 1)\n"
            ),
            # Names that only start with "tests" are not the test package.
            "modules/names.py": "import testsuite\nfrom testsupport import tests\n",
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
            # A quoted identifier.
            "modules/f.py": "Q = 'SET LOCAL \"app.owner_id\" = x'\n",
            "modules/g.py": 'Q = \'set "app"."owner_id" to default\'\n',
            # A session default is a write too.
            "modules/h.py": "Q = \"ALTER ROLE kanakku_api SET app.owner_id = 'x'\"\n",
            # A bound or built name, in a module that names the setting.
            "modules/i.py": NAMES_OWNER + 'Q = "SELECT set_config(:k, :v, true)"\n',
            "modules/j.py": NAMES_OWNER + 'Q = "select set_config(" + K\n',
            "modules/k.py": NAMES_OWNER + "q = select(func.set_config(K, v, True))\n",
        },
    )
    assert find_owner_context_writes(package) == [
        "modules/a.py:1",
        "modules/b.py:1",
        "modules/c.py:2",
        "modules/d.py:1",
        "modules/e.py:1",
        "modules/f.py:1",
        "modules/g.py:1",
        "modules/h.py:1",
        "modules/i.py:2",
        "modules/j.py:2",
        "modules/k.py:2",
    ]


def test_owner_context_reads_are_not_reported(tmp_path):
    package = _write_package(
        tmp_path,
        {
            # Reading the setting, as RLS policies do, is not a write.
            "modules/policy.py": (
                "P = \"owner_id = current_setting('app.owner_id', true)::uuid\"\n"
            ),
            # A literal other setting, next to a read of the owner.
            "modules/timeout.py": (
                "Q = \"SELECT set_config('statement_timeout', :ms, true)\"\n"
                "P = \"current_setting('app.owner_id', true)\"\n"
            ),
            # A bound name where nothing names the owner setting.
            "modules/bound.py": 'Q = "SELECT set_config(:k, :v, true)"\n',
            # Prose in a docstring runs no SQL.
            "modules/doc.py": (
                '"""The unit of work runs set_config(...) for app.owner_id."""\n'
            ),
        },
    )
    assert find_owner_context_writes(package) == []


def test_owner_context_writes_in_migrations_are_reported(tmp_path):
    migrations = tmp_path / "alembic"
    path = migrations / "versions" / "0099_probe.py"
    path.parent.mkdir(parents=True)
    path.write_text(
        "def upgrade():\n"
        '    op.execute("""\n'
        "        CREATE FUNCTION identity.probe(p_owner uuid) RETURNS void\n"
        "        LANGUAGE plpgsql SECURITY DEFINER AS $$\n"
        "        BEGIN\n"
        "            PERFORM set_config('app.owner_id', p_owner::text, true);\n"
        "        END $$\n"
        '    """)\n',
        encoding="utf-8",
    )
    assert find_owner_context_writes(migrations) == ["versions/0099_probe.py:2"]


def test_only_the_unit_of_work_sets_the_owner_context():
    assert find_owner_context_writes(Path(kanakku.__file__).parent) == []


def test_migrations_do_not_set_the_owner_context():
    assert (ALEMBIC_DIR / "env.py").is_file()
    assert find_owner_context_writes(ALEMBIC_DIR) == []
