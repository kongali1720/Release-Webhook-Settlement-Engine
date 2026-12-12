import pytest
from fastapi.testclient import TestClient
from app.db import init_db
from app.main import app
from app.ledger import create_account

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv(
        "PROVIDER_WEBHOOK_SECRET",
        "test-secret-that-is-at-least-32-characters"
    )

    init_db()
    create_account("test_account", "USD", 1000000)

    with TestClient(app) as test_client:
        yield test_client
