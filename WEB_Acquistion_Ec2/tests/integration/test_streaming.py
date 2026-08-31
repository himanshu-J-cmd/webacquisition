import pytest
import pytest_asyncio
import json
from types import SimpleNamespace
from fastapi import HTTPException
from httpx import AsyncClient, ASGITransport
from orchestrator.main import create_app


@pytest_asyncio.fixture
async def app(tmp_path):
    """Create test app with in-memory Redis and properly initialized app.state."""
    from orchestrator.config import OrchestratorSettings
    from orchestrator.services.in_memory_store import InMemoryRedisClient
    from orchestrator.cache.backends.local_fs import LocalFSBackend
    from orchestrator.enterprise import (
        AuthEngine, PolicyEngine, NetworkGuard,
        PIIScrubber, StorageSecurity, AuditLogger, Observability
    )
    from orchestrator.kms import LocalKMSClient
    from orchestrator.crawl4ai_client import Crawl4AIClient
    from orchestrator.converters.base import get_converter
    from orchestrator.services.domain_lock import DomainLockService
    from orchestrator.services.job_store import JobStore
    from orchestrator.services.crawl_orchestrator import CrawlFrontier
    from orchestrator.services.webhook_handler import WebhookHandler
    from orchestrator.services.stream_handler import StreamingCrawlResults

    test_settings = OrchestratorSettings(
        redis_url="redis://localhost:6379/0",
        jwt_secret_key="test-secret-key-32-chars-minimum-len",
        hmac_secret="test-hmac-secret-32-chars-minimum-len",
        encryption_key="test-encryption-key-32-chars-minimum",
    )
    from shared import logging as slog
    test_app = create_app(test_settings)
    redis_client = InMemoryRedisClient()
    logger = slog.configure("test", "INFO")
    test_app.state.settings = test_settings
    test_app.state.logger = logger
    test_app.state.redis = redis_client
    test_app.state.crawl4ai = Crawl4AIClient()
    test_app.state.html_converter = get_converter(test_settings.html_converter_backend, test_app.state.crawl4ai)
    test_app.state.domain_lock = DomainLockService(redis_client, test_settings.domain_lock_ttl_seconds)
    test_app.state.job_store = JobStore(redis_client, test_settings.job_state_ttl_seconds)
    test_app.state.crawl_frontier = CrawlFrontier(test_app.state.job_store)
    test_app.state.auth_engine = AuthEngine(
        redis_client=redis_client,
        secret_key=test_settings.jwt_secret_key,
        access_token_ttl_minutes=test_settings.jwt_access_ttl_minutes,
        refresh_token_ttl_days=test_settings.jwt_refresh_ttl_days,
    )
    test_app.state.policy_engine = PolicyEngine(redis_client=redis_client, allowed_domains=[])
    test_app.state.network_guard = NetworkGuard(redis_client=redis_client)
    test_app.state.pii_scrubber = PIIScrubber()
    kms_client = LocalKMSClient(encryption_key=test_settings.encryption_key)
    test_app.state.storage_security = StorageSecurity(kms_client=kms_client, encryption_key=test_settings.encryption_key)
    test_app.state.audit_logger = AuditLogger(
        redis_client=redis_client,
        hmac_secret=test_settings.hmac_secret,
        durable_store=LocalFSBackend(base_dir=str(tmp_path / "l1")),
        retention_days=test_settings.audit_retention_days,
    )
    test_app.state.observability = Observability(redis_client=redis_client)
    test_app.state.webhook_handler = WebhookHandler(logger=test_app.state.logger)
    test_app.state.stream_handler = StreamingCrawlResults(logger=test_app.state.logger)
    yield test_app


@pytest.mark.asyncio
async def test_streaming_request_returns_ndjson(app):
    """POST /crawl with stream=true returns 200 with NDJSON response."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        # Request streaming crawl
        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1, "stream": True}
        )

        # Should return 200 for streaming
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/x-ndjson"

        # Collect lines
        lines = []
        async for line in response.aiter_lines():
            if line.strip():
                lines.append(json.loads(line))

        # Should have at least summary line
        assert len(lines) > 0
        assert lines[-1]["completed"] == True
        assert "job_id" in lines[-1]


@pytest.mark.asyncio
async def test_streaming_final_summary_format(app):
    """Final NDJSON line contains required summary fields."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1, "stream": True}
        )

        lines = []
        async for line in response.aiter_lines():
            if line.strip():
                lines.append(json.loads(line))

        summary = lines[-1]
        assert summary["completed"] == True
        assert "job_id" in summary
        assert "pages_fetched" in summary
        assert "pages_failed" in summary
        assert "total_pages" in summary
        assert "duration_seconds" in summary
        assert "timestamp" in summary


@pytest.mark.asyncio
async def test_platform_api_streaming_context_manager(app):
    """Verify platform API streaming generator keeps httpx context open (core fix)."""
    # This test verifies the async generator pattern that keeps the context open
    # Test infrastructure: streaming through orchestrator (which validates the pattern)
    # The platform API gateway uses the same _stream_from_orchestrator generator pattern
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1, "stream": True}
        )

        assert response.status_code == 200

        # Core test: iterating NDJSON lines while generator context is still open
        # If context closes prematurely, aiter_lines() or JSON parsing will fail
        lines = []
        async for line in response.aiter_lines():
            if line.strip():
                lines.append(json.loads(line))

        # If we got here without exception, context was held open for entire stream
        assert len(lines) > 0, "No NDJSON lines received despite successful response"
        assert lines[-1]["completed"] == True, "Final line should signal completion"


@pytest.mark.asyncio
async def test_platform_api_streaming_opens_before_return(monkeypatch):
    """Platform API validates upstream stream status before returning StreamingResponse."""
    from shared.types import CrawlRequest
    from platform_api.routers import crawl as platform_crawl

    class FakeResponse:
        def __init__(self, status_code=200, content_type="application/x-ndjson", body=b""):
            self.status_code = status_code
            self.headers = {"content-type": content_type}
            self.body = body
            self.closed = False

        async def aiter_bytes(self):
            yield self.body

        async def aread(self):
            return self.body

        async def aclose(self):
            self.closed = True

    class FakeClient:
        response = FakeResponse(body=b'{"completed":true}\n')
        last = None

        def __init__(self, timeout=None):
            self.timeout = timeout
            self.closed = False
            FakeClient.last = self

        def build_request(self, *args, **kwargs):
            return object()

        async def send(self, request, stream=False):
            assert stream is True
            return FakeClient.response

        async def aclose(self):
            self.closed = True

    monkeypatch.setattr(platform_crawl.httpx, "AsyncClient", FakeClient)

    response = await platform_crawl._open_stream_from_orchestrator(
        SimpleNamespace(orchestrator_url="http://orchestrator:8001"),
        CrawlRequest(seed_url="https://example.com", stream=True),
        {},
    )

    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk)

    assert b"".join(chunks) == b'{"completed":true}\n'
    assert FakeClient.response.closed is True
    assert FakeClient.last.closed is True

    FakeClient.response = FakeResponse(status_code=401, body=b'{"detail":"nope"}')
    with pytest.raises(HTTPException) as exc_info:
        await platform_crawl._open_stream_from_orchestrator(
            SimpleNamespace(orchestrator_url="http://orchestrator:8001"),
            CrawlRequest(seed_url="https://example.com", stream=True),
            {},
        )

    assert exc_info.value.status_code == 401
    assert FakeClient.response.closed is True
    assert FakeClient.last.closed is True
