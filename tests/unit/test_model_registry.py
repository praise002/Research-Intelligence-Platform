import subprocess
import sys


def test_app_alone_loads_every_model():
    """
    Runs in a fresh interpreter: other tests import all models, which hid that
    the running app could not resolve its relationships.
    """
    code = "import src.main; from sqlalchemy.orm import configure_mappers; configure_mappers()"

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr[-800:]
