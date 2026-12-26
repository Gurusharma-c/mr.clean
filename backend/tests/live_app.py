"""Real HTTP fixture; refuses to start without an explicit temporary test root."""
import os
from pathlib import Path
from unittest.mock import patch

root = Path(os.environ["MRCLEAN_TEST_ROOT"]).resolve()
root.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{root / 'test.db'}"
env_file = Path(__file__).parents[1] / ".env"
original_is_file = Path.is_file
with patch.object(Path, "is_file", lambda path: False if path == env_file else original_is_file(path)):
    from app import db

db.STORE = root / "storage"
db.STORE.mkdir(exist_ok=True)
from app.main import app
