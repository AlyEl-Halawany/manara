import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from manara.config import Settings  # noqa: E402
from manara.db import Database  # noqa: E402
from manara.store import Store  # noqa: E402


@pytest.fixture()
def settings(tmp_path) -> Settings:
    settings = Settings(db_path=tmp_path / "test.db")
    settings.probe_timeout = 0.2
    return settings


@pytest.fixture()
def store(settings) -> Store:
    return Store(Database(settings.db_path))
