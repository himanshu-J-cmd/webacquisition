"""Full-stack tests for public platform-api routing."""

import os
import pytest
import pytest_asyncio
import httpx


PLATFORM_API_URL = os.getenv("PLATFORM_API_URL", "http://platform-api:8000")


@pytest_asyncio.fixture
async def public_client():
    async with httpx.AsyncClient(base_url=PLATFORM_API_URL, timeout=30) as client:
        try:
            health = await client.get("/health")
        except httpx.RequestError as exc:
            pytest.skip(f"platform-api is not reachable at {PLATFORM_API_URL}: {exc}")
        if health.status_code != 200:
            pytest.skip(f"platform-api health check failed: {health.status_code}")
        yield client


@pytest_asyncio.fixture
async def jwt_token(public_client):
    response = await public_client.post(
        "/auth/token",
        json={"username": "operator", "password": "password"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["refresh_token"]
    return data["access_token"], data["refresh_token"]


@pytest.mark.asyncio
async def test_jwt_token_creation_via_platform_api(public_client):
    response = await public_client.post(
        "/auth/token",
        json={"username": "operator", "password": "password"},
    )
    assert response.status_code == 200, response.text
    assert "access_token" in response.json()


@pytest.mark.asyncio
async def test_jwt_refresh_via_platform_api(public_client, jwt_token):
    _, refresh_token = jwt_token
    response = await public_client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 200, response.text
    assert response.json()["access_token"]


@pytest.mark.asyncio
async def test_jwt_revoke_via_platform_api(public_client, jwt_token):
    access_token, _ = jwt_token
    response = await public_client.post(
        "/auth/revoke",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_audit_logs_via_platform_api(public_client, jwt_token):
    access_token, _ = jwt_token
    response = await public_client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 200, response.text
    assert "records" in response.json()


@pytest.mark.asyncio
async def test_metrics_via_platform_api_requires_auth(public_client):
    response = await public_client.get("/api/v1/metrics")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_metrics_via_platform_api_with_bearer(public_client, jwt_token):
    access_token, _ = jwt_token
    response = await public_client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 200, response.text
    assert "crawl_jobs_total" in response.text


@pytest.mark.asyncio
async def test_crawl_with_jwt_via_platform_api(public_client, jwt_token):
    access_token, _ = jwt_token
    response = await public_client.post(
        "/crawl",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"seed_url": "https://example.com", "max_pages": 1},
    )
    assert response.status_code == 202, response.text
    assert response.json()["job_id"]


@pytest.mark.asyncio
async def test_streaming_crawl_via_platform_api(public_client, jwt_token):
    access_token, _ = jwt_token
    async with public_client.stream(
        "POST",
        "/crawl",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"seed_url": "https://example.com", "max_pages": 1, "stream": True},
    ) as response:
        assert response.status_code == 200, await response.aread()
        assert response.headers["content-type"].startswith("application/x-ndjson")
        lines = [line async for line in response.aiter_lines() if line]
    assert lines
    assert '"completed": true' in lines[-1] or '"completed":true' in lines[-1]


@pytest.mark.asyncio
async def test_scrape_requires_jwt_through_platform_api(public_client):
    response = await public_client.post(
        "/scrape",
        json={"url": "https://example.com", "formats": ["markdown"]},
    )
    assert response.status_code == 401
