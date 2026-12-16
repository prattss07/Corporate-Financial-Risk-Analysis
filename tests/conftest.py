import pytest
from fastapi.testclient import TestClient

from backend.api import app
from database import database as db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")  # temp DB for this test only
    with TestClient(app) as c:   # `with` makes the startup (lifespan) run
        yield c