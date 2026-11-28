"""AC-STB-1: every module imports and every prompt file parses."""

import importlib
from pathlib import Path

import pytest
import yaml

SRC = Path(__file__).resolve().parents[2] / "src"
MODULES = sorted(
    ".".join(path.relative_to(SRC.parent).with_suffix("").parts)
    for path in SRC.rglob("*.py")
)
PROMPT_FILES = sorted((SRC / "agent" / "prompts").glob("*.yaml"))


@pytest.mark.parametrize("module", MODULES)
def test_import_module_succeeds(module: str):
    importlib.import_module(module)


@pytest.mark.parametrize("path", PROMPT_FILES, ids=lambda p: p.name)
def test_load_prompt_file_has_system_and_user(path: Path):
    prompt = yaml.safe_load(path.read_text())

    assert prompt["system"] and prompt["user"]
    assert "TODO" not in prompt["system"] + prompt["user"]
