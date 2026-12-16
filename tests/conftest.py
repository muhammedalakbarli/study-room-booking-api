from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from main import app
from tests.helpers import TOKEN


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Client with a valid token and a fresh, empty database for every test."""
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(settings, "api_token", TOKEN)
    with TestClient(app, headers={"X-Token": TOKEN}) as test_client:  # "with" runs the startup code
        yield test_client
