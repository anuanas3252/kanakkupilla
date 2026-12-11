"""Prove that each import-linter contract in pyproject.toml fires.

The contracts encode ARCHITECTURE 6.3 and SR-18. Each case writes a probe `kanakku`
package with one violation and runs the real `lint-imports` CLI on the real
configuration. PYTHONPATH puts the probe ahead of the installed package.
"""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
PYPROJECT = BACKEND_DIR / "pyproject.toml"
LINT_IMPORTS = Path(sys.executable).parent / "lint-imports"

# The probe always has the real top-level layout, because import-linter rejects a
# forbidden internal module that does not exist. The same goes for the container of a
# layers contract, so the identity module is part of the skeleton.
SKELETON = ("kernel", "platform", "modules", "modules/identity", "entrypoints")

# One case per violation: (contract id, probe files under kanakku/, the import line
# that lint-imports must report). Every contract needs at least one case.
BROKEN_CASES = [
    pytest.param(
        "kernel-is-pure",
        {"kernel/bad.py": "import sqlalchemy\n"},
        "kanakku.kernel.bad -> sqlalchemy",
        id="kernel-imports-sqlalchemy",
    ),
    pytest.param(
        "kernel-is-pure",
        {"kernel/bad.py": "import kanakku.platform\n"},
        "kanakku.kernel.bad -> kanakku.platform",
        id="kernel-imports-platform",
    ),
    # The kernel forbids what a domain package forbids: a task queue and HTTP too.
    pytest.param(
        "kernel-is-pure",
        {"kernel/bad.py": "import celery\n"},
        "kanakku.kernel.bad -> celery",
        id="kernel-imports-celery",
    ),
    pytest.param(
        "kernel-is-pure",
        {"kernel/bad.py": "from requests import get\n"},
        "kanakku.kernel.bad -> requests",
        id="kernel-imports-requests",
    ),
    pytest.param(
        "platform-imports-no-module",
        {"platform/bad.py": "import kanakku.modules\n"},
        "kanakku.platform.bad -> kanakku.modules",
        id="platform-imports-modules",
    ),
    pytest.param(
        "platform-imports-no-module",
        {"platform/bad.py": "import kanakku.entrypoints\n"},
        "kanakku.platform.bad -> kanakku.entrypoints",
        id="platform-imports-entrypoints",
    ),
    pytest.param(
        "sr18-outbound-http",
        {"modules/bad.py": "import httpx\n"},
        "kanakku.modules.bad -> httpx",
        id="module-imports-httpx",
    ),
    pytest.param(
        "sr18-outbound-http",
        {"modules/bad.py": "import httpx2\n"},
        "kanakku.modules.bad -> httpx2",
        id="module-imports-httpx2",
    ),
    pytest.param(
        "sr18-outbound-http",
        {"platform/bad.py": "from httpx2 import Client\n"},
        "kanakku.platform.bad -> httpx2",
        id="platform-imports-httpx2",
    ),
    pytest.param(
        "sr18-outbound-http",
        {"entrypoints/bad.py": "from requests import get\n"},
        "kanakku.entrypoints.bad -> requests",
        id="entrypoint-imports-requests",
    ),
    # The layers contract (rule 4). Each probe creates the higher layer it imports.
    pytest.param(
        "identity-layers",
        {
            "modules/identity/router.py": "",
            "modules/identity/models.py": (
                "from kanakku.modules.identity import router\n"
            ),
        },
        "kanakku.modules.identity.models -> kanakku.modules.identity.router",
        id="identity-models-imports-router",
    ),
    pytest.param(
        "identity-layers",
        {
            "modules/identity/commands.py": "",
            "modules/identity/repository.py": (
                "from kanakku.modules.identity import commands\n"
            ),
        },
        "kanakku.modules.identity.repository -> kanakku.modules.identity.commands",
        id="identity-repository-imports-commands",
    ),
    pytest.param(
        "identity-layers",
        {
            "modules/identity/repository.py": "",
            "modules/identity/domain/bad.py": (
                "from kanakku.modules.identity import repository\n"
            ),
        },
        "kanakku.modules.identity.domain.bad -> kanakku.modules.identity.repository",
        id="identity-domain-imports-repository",
    ),
    pytest.param(
        "identity-layers",
        {
            "modules/identity/tasks.py": "",
            "modules/identity/domain/bad.py": (
                "from kanakku.modules.identity import tasks\n"
            ),
        },
        "kanakku.modules.identity.domain.bad -> kanakku.modules.identity.tasks",
        id="identity-domain-imports-tasks",
    ),
    pytest.param(
        "identity-layers",
        {
            "modules/identity/public/commands.py": "",
            "modules/identity/commands.py": (
                "from kanakku.modules.identity.public import commands\n"
            ),
        },
        "kanakku.modules.identity.commands -> kanakku.modules.identity.public.commands",
        id="identity-commands-imports-public-commands",
    ),
    # `domain/` has no I/O. The wildcard covers every module, so one case uses another.
    pytest.param(
        "domain-has-no-io",
        {"modules/identity/domain/bad.py": "import sqlalchemy\n"},
        "kanakku.modules.identity.domain.bad -> sqlalchemy",
        id="domain-imports-sqlalchemy",
    ),
    pytest.param(
        "domain-has-no-io",
        {"modules/identity/domain/bad.py": "import fastapi\n"},
        "kanakku.modules.identity.domain.bad -> fastapi",
        id="domain-imports-fastapi",
    ),
    pytest.param(
        "domain-has-no-io",
        {
            "platform/db.py": "",
            "modules/identity/domain/bad.py": "import kanakku.platform.db\n",
        },
        "kanakku.modules.identity.domain.bad -> kanakku.platform.db",
        id="domain-imports-platform-db",
    ),
    pytest.param(
        "domain-has-no-io",
        {"modules/identity/domain/bad.py": "import kanakku.entrypoints\n"},
        "kanakku.modules.identity.domain.bad -> kanakku.entrypoints",
        id="domain-imports-entrypoints",
    ),
    pytest.param(
        "domain-has-no-io",
        {"modules/ledger/domain/bad.py": "import sqlalchemy\n"},
        "kanakku.modules.ledger.domain.bad -> sqlalchemy",
        id="another-modules-domain-imports-sqlalchemy",
    ),
]

COMPLIANT_PROBE = {
    "kernel/money.py": "import decimal\n",
    "platform/db.py": "import sqlalchemy\nfrom kanakku.kernel import money\n",
    "modules/x.py": "import urllib.parse\nfrom kanakku.platform import db\n",
    "entrypoints/api.py": "import fastapi\nfrom kanakku.modules import x\n",
    # Every identity layer imports only downward.
    "modules/identity/router.py": "from kanakku.modules.identity import commands\n",
    "modules/identity/commands.py": (
        "from kanakku.modules.identity import repository\n"
        "from kanakku.modules.identity.domain import rules\n"
    ),
    "modules/identity/repository.py": "from kanakku.modules.identity import models\n",
    "modules/identity/models.py": "",
    "modules/identity/domain/rules.py": "from kanakku.kernel import money\n",
    "modules/identity/public/commands.py": (
        "from kanakku.modules.identity import commands\n"
    ),
}


def _contract_ids() -> set[str]:
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    contracts = config.get("tool", {}).get("importlinter", {}).get("contracts", [])
    return {contract["id"] for contract in contracts}


def _write_probe(root: Path, files: dict[str, str]) -> None:
    package = root / "kanakku"
    for name in SKELETON:
        (package / name).mkdir(parents=True)
    for relative, source in files.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    for directory in [package, *package.rglob("*")]:
        if directory.is_dir():
            (directory / "__init__.py").touch()


def _lint_imports(
    probe_root: Path, *contract_ids: str
) -> subprocess.CompletedProcess[str]:
    selected = [arg for cid in contract_ids for arg in ("--contract", cid)]
    env = {**os.environ, "PYTHONPATH": str(probe_root), "COLUMNS": "200"}
    return subprocess.run(  # noqa: S603 - fixed executable and arguments, no shell
        [str(LINT_IMPORTS), "--no-cache", "--no-logo", *selected, str(PYPROJECT)],
        cwd=probe_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_every_contract_has_a_broken_probe():
    assert _contract_ids() == {case.values[0] for case in BROKEN_CASES}


@pytest.mark.parametrize(("contract_id", "files", "reported"), BROKEN_CASES)
def test_contract_fires_on_probe(tmp_path, contract_id, files, reported):
    _write_probe(tmp_path, files)
    result = _lint_imports(tmp_path, contract_id)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Contracts: 0 kept, 1 broken." in result.stdout
    assert reported in result.stdout


def test_all_contracts_keep_on_compliant_probe(tmp_path):
    _write_probe(tmp_path, COMPLIANT_PROBE)
    result = _lint_imports(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Contracts: {len(_contract_ids())} kept, 0 broken." in result.stdout
