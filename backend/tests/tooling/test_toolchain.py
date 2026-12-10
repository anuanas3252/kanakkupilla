"""Checks on the backend toolchain configuration in pyproject.toml."""

import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_dev_group_installs_every_extra():
    """Ruling G2: a plain `uv run` sees the packages of every optional extra."""
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    extras = set(config["project"]["optional-dependencies"])
    self_references = [
        match
        for requirement in config["dependency-groups"]["dev"]
        if (match := re.fullmatch(r"kanakku\[(?P<extras>[^\]]*)\]", requirement))
    ]
    assert len(self_references) == 1
    listed = {extra.strip() for extra in self_references[0]["extras"].split(",")}
    assert listed == extras
