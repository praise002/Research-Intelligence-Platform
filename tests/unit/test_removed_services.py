"""AC-STB-14: Celery, Tavily and Apify are fully removed."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REMOVED = re.compile(r"celery|tavily|apify", re.IGNORECASE)


def test_no_references_to_removed_services():
    files = [ROOT / "compose.yaml", ROOT / ".env.example", ROOT / "Makefile"]
    files += (ROOT / "requirements").glob("*.txt")
    files += [p for p in (ROOT / "src").rglob("*") if p.suffix in {".py", ".yaml"}]

    found = [str(p.relative_to(ROOT)) for p in files if REMOVED.search(p.read_text())]

    assert found == []
