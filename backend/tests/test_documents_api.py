from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core import auth
from app.main import app

client = TestClient(app)


def test_list_documents_empty_or_populated() -> None:
    response = client.get("/api/v1/documents")
    assert response.status_code == 200
    data = response.json()
    assert "documents" in data
    assert "total" in data
    assert data["total"] == len(data["documents"])


def test_document_stats() -> None:
    response = client.get("/api/v1/documents/stats/summary")
    assert response.status_code == 200
    data = response.json()
    assert "documents_total" in data
    assert "chunks_total" in data


@pytest.mark.parametrize("path", ["", "/stats/summary", "/some-id"])
def test_documents_require_login(path: str, monkeypatch) -> None:
    app.dependency_overrides.clear()  # drop the logged-in test user
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(clerk_secret_key="sk"))
    assert client.get(f"/api/v1/documents{path}").status_code == 401
