import pytest
import httpx
from fastapi.testclient import TestClient
from platform_api.main import create_app
from platform_api.config import PlatformAPISettings
from platform_api.routers.scrape import _scrape_upstream_timeout_seconds
from orchestrator.services.in_memory_store import InMemoryRedisClient


@pytest.fixture
def app_with_key(monkeypatch):
    redis_client = InMemoryRedisClient(persist=False)
    monkeypatch.setattr("platform_api.main.aioredis.from_url", lambda *_, **__: redis_client)
    settings = PlatformAPISettings(admin_api_keys=["valid-key"])
    app = create_app(settings)
    return app


@pytest.fixture
def client(app_with_key):
    with TestClient(app_with_key, raise_server_exceptions=False) as c:
        yield c


def test_scrape_proxies_to_orchestrator(client, respx_mock):
    respx_mock.post("http://orchestrator:8001/scrape").mock(
        return_value=httpx.Response(200, json={
            "status": "ok",
            "document": {
                "markdown": "# Hello",
                "source_url": "https://example.com",
                "fetched_at": "2026-01-01T00:00:00Z",
            }
        })
    )
    resp = client.post("/scrape", json={"url": "https://example.com"}, headers={"X-API-Key": "valid-key"})
    assert resp.status_code == 200


def test_scrape_surfaces_plain_text_upstream_error(client, respx_mock):
    respx_mock.post("http://orchestrator:8001/scrape").mock(
        return_value=httpx.Response(500, text="Internal Server Error")
    )
    resp = client.post("/scrape", json={"url": "https://example.com"}, headers={"X-API-Key": "valid-key"})
    assert resp.status_code == 500
    body = resp.json()
    assert body["detail"]["upstream_text"] == "Internal Server Error"
    assert body["detail"]["code"] == 500


def test_scrape_forwards_cache_context(client, respx_mock):
    captured: dict = {}

    def _capture(request):
        captured["json"] = request.read().decode()
        return httpx.Response(200, json={
            "status": "ok",
            "document": {
                "html": "<html></html>",
                "source_url": "https://example.com",
                "fetched_at": "2026-01-01T00:00:00Z",
            },
        })

    respx_mock.post("http://orchestrator:8001/scrape").mock(side_effect=_capture)
    ctx = {"oem": "kia", "step_id": "visit", "make": "Kia"}
    resp = client.post(
        "/scrape",
        json={
            "url": "https://example.com",
            "formats": ["html"],
            "cache_context": ctx,
        },
        headers={"X-API-Key": "valid-key"},
    )
    assert resp.status_code == 200
    import json
    upstream = json.loads(captured["json"])
    assert upstream.get("cache_context") == ctx


def test_scrape_upstream_timeout_uses_minimum_for_kia_login():
    assert _scrape_upstream_timeout_seconds(30_000) == 180.0


def test_scrape_upstream_timeout_scales_with_large_page_timeout():
    assert _scrape_upstream_timeout_seconds(300_000) == 390.0
