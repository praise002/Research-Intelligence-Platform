from src.agent.output_guards import run_all_output_guards
from src.config import settings


def test_output_guards_use_configured_source_minimum(monkeypatch):
    monkeypatch.setattr(settings, "MIN_SOURCE_COUNT", 2)

    _, warnings = run_all_output_guards("short", source_count=2)

    assert warnings == []
