"""Tooling tests import infra/scripts/*.py as top-level modules (ruling G4)."""

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "infra" / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
