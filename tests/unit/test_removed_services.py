"""
AC-STB-14: Tavily and Apify are fully removed. Celery runs jobs in development
only (D13): production must not need it.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REMOVED = re.compile(r"tavily|apify", re.IGNORECASE)
CELERY_IMPORT = re.compile(r"^\s*(from|import) (celery|kombu)\b", re.MULTILINE)


def test_no_references_to_removed_services():
    files = [ROOT / "compose.yaml", ROOT / ".env.example", ROOT / "Makefile"]
    files += (ROOT / "requirements").glob("*.txt")
    files += [p for p in (ROOT / "src").rglob("*") if p.suffix in {".py", ".yaml"}]

    found = [str(p.relative_to(ROOT)) for p in files if REMOVED.search(p.read_text())]

    assert found == []


def test_celery_is_not_needed_in_production():
    importers = [
        str(path.relative_to(ROOT / "src"))
        for path in (ROOT / "src").rglob("*.py")
        if CELERY_IMPORT.search(path.read_text())
    ]

    assert importers == ["tasks/celery_app.py"]
    assert "celery" not in (ROOT / "requirements" / "base.txt").read_text().lower()
    assert "celery" in (ROOT / "requirements" / "dev.txt").read_text()
