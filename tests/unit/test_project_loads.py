"""AC-STB-1: every module imports. Prompts are modules too (see tests/unit/agent)."""

import importlib
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
MODULES = sorted(
    ".".join(path.relative_to(SRC.parent).with_suffix("").parts)
    for path in SRC.rglob("*.py")
)


@pytest.mark.parametrize("module", MODULES)
def test_import_module_succeeds(module: str):
    importlib.import_module(module)
