"""SR-18: outbound HTTP goes only through `platform/http`.

The import-linter contract `sr18-outbound-http` forbids `httpx`, `httpx2`, and
`requests`. grimp reduces external imports to their top-level package, so a contract
cannot forbid `urllib.request` or `http.client` without also forbidding `urllib.parse`
and `http.HTTPStatus`. This AST scan covers those modules, and `aiohttp`.
"""

from pathlib import Path

import kanakku
from tests.architecture.boundaries import RAW_HTTP_MODULES, find_forbidden_imports


def _write_package(root: Path, files: dict[str, str]) -> Path:
    package = root / "kanakku"
    for relative, source in files.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    for directory in [package, *package.rglob("*")]:
        if directory.is_dir():
            (directory / "__init__.py").touch()
    return package


def test_raw_http_imports_are_reported_in_every_form(tmp_path):
    package = _write_package(
        tmp_path,
        {
            "kernel/a.py": "import urllib.request\n",
            "kernel/b.py": "from urllib import parse, request\n",
            "platform/c.py": "from urllib.request import urlopen\n",
            "platform/d.py": "import http.client as hc\n",
            "modules/e/f.py": "from http import client\n",
            "modules/e/__init__.py": "from http.client import HTTPConnection\n",
            "entrypoints/g.py": (
                "import aiohttp.client\nfrom aiohttp import ClientSession\n"
            ),
        },
    )
    assert find_forbidden_imports(package, RAW_HTTP_MODULES) == [
        "kanakku.entrypoints.g -> aiohttp",
        "kanakku.kernel.a -> urllib.request",
        "kanakku.kernel.b -> urllib.request",
        "kanakku.modules.e -> http.client",
        "kanakku.modules.e.f -> http.client",
        "kanakku.platform.c -> urllib.request",
        "kanakku.platform.d -> http.client",
    ]


def test_neighbouring_stdlib_imports_are_allowed(tmp_path):
    package = _write_package(
        tmp_path,
        {
            "platform/ok.py": (
                "import urllib.parse\n"
                "from urllib import parse\n"
                "from http import HTTPStatus\n"
                "import http\n"
                "from . import client\n"
                "from .request import x\n"
            ),
        },
    )
    assert find_forbidden_imports(package, RAW_HTTP_MODULES) == []


def test_real_package_has_no_raw_http_imports():
    package = Path(kanakku.__file__).parent
    assert find_forbidden_imports(package, RAW_HTTP_MODULES) == []
