import os
import tempfile
from pathlib import Path

import pytest

_test_dir = tempfile.TemporaryDirectory(prefix="supply-chain-tests-")
_root = Path(_test_dir.name)
os.environ["DATABASE_URL"] = f"sqlite:///{(_root / 'test.db').as_posix()}"
os.environ["CHECKPOINT_PATH"] = str(_root / "checkpoints.db")
os.environ["ALERT_CACHE_PATH"] = str(_root / "cache.json")
os.environ["MONGO_URL"] = ""
os.environ["USE_LLM"] = "false"

@pytest.fixture(scope="session", autouse=True)
def temporary_test_storage():
    from app.db.seed import seed_database
    seed_database(reset=False)
    yield
    from app.agents.graph import graph_app
    from app.db.database import engine
    graph_app.checkpointer.conn.close()
    engine.dispose()
    _test_dir.cleanup()
