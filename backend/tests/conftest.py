"""Keep every API test away from real local credentials, records and uploads."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

_TEST_ROOT = tempfile.TemporaryDirectory(prefix="mrclean-api-tests-")
_ROOT = Path(_TEST_ROOT.name)
_PREVIOUS_DATABASE_URL = os.environ.get("DATABASE_URL")
os.environ["DATABASE_URL"] = f"sqlite:///{_ROOT / 'test.db'}"
_original_is_file = Path.is_file
_env_file = Path(__file__).parents[1] / ".env"

# The application can still load its normal configuration outside tests.
with patch.object(Path, "is_file", lambda path: False if path == _env_file else _original_is_file(path)):
    from app import db
    import app.main as main_module

db.STORE = _ROOT / "storage"
db.STORE.mkdir()
main_module.STORE = db.STORE


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    store = tmp_path / "storage"
    store.mkdir()
    monkeypatch.setattr(main_module, "STORE", store)
    monkeypatch.setattr(db, "STORE", store)


def pytest_sessionfinish(session, exitstatus):
    db.engine.dispose()
    _TEST_ROOT.cleanup()
    if _PREVIOUS_DATABASE_URL is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = _PREVIOUS_DATABASE_URL
