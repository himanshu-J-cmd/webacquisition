import pytest
from fastapi.testclient import TestClient
from platform_api.main import create_app
from platform_api.config import PlatformAPISettings
from orchestrator.services.in_memory_store import InMemoryRedisClient


@pytest.fixture
def app(monkeypatch):
    redis_client = InMemoryRedisClient(persist=False)
    monkeypatch.setattr("platform_api.main.aioredis.from_url", lambda *_, **__: redis_client)
    settings = PlatformAPISettings(
        redis_url="redis://localhost:6379/0",
        admin_api_keys=["admin-test-key"],
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_missing_api_key_returns_401(client):
    resp = client.post("/scrape", json={"url": "https://example.com"})
    assert resp.status_code == 401


def test_health_no_auth_required(client):
    resp = client.get("/health")
    assert resp.status_code == 200
