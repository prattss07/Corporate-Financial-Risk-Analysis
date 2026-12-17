import pytest
from fastapi.testclient import TestClient

from backend import engine_adapter as engine
from backend.api import app
from database import database as db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(engine, "USE_MOCK", True)
    monkeypatch.setattr(engine, "USE_MOCK_RAG", True)
    with TestClient(app) as c:
        yield c