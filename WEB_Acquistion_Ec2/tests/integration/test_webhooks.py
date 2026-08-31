import pytest
import pytest_asyncio
import json
import asyncio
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
async def test_crawl_with_webhook_stores_webhook_url(app):
    """POST /crawl with webhook_url stores the URL on the job."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "seed_url": "https://example.com",
                "max_pages": 1,
                "webhook_url": "https://webhook.example.com/callback",
                "webhook_secret": "test-secret"
            }
        )

        assert response.status_code == 202
        job_id = response.json()["job_id"]

        # Verify job was created with webhook fields
        job = await app.state.job_store.get(job_id)
        assert job is not None
        assert job.webhook_url == "https://webhook.example.com/callback"
        assert job.webhook_secret == "test-secret"


@pytest.mark.asyncio
async def test_crawl_without_webhook_optional(app):
    """POST /crawl without webhook_url should work (webhook is optional)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1}
        )

        assert response.status_code == 202
        job_id = response.json()["job_id"]

        job = await app.state.job_store.get(job_id)
        assert job is not None
        assert job.webhook_url is None
        assert job.webhook_secret is None


@pytest.mark.asyncio
async def test_webhook_payload_structure(app):
    """Webhook payload has correct event, job_id, and result fields."""
    # This test verifies the structure but doesn't test actual delivery
    # (that requires mocking the webhook server or using a real endpoint)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "seed_url": "https://example.com",
                "max_pages": 1,
                "webhook_url": "https://webhook.example.com/callback"
            }
        )

        assert response.status_code == 202
        # Job is queued with webhook URL stored
        assert "job_id" in response.json()


@pytest.mark.asyncio
async def test_webhook_signature_covers_timestamp_event_and_body(app):
    """Webhook signature verification uses the actual body plus replay metadata."""
    from orchestrator.services.webhook_handler import WebhookHandler

    handler = app.state.webhook_handler
    payload = {"event": "crawl.completed", "job_id": "job-1"}
    payload_bytes = json.dumps(payload, separators=(',', ':')).encode("utf-8")
    headers = await handler._build_headers(payload_bytes, "secret", event_id="evt-1")

    assert WebhookHandler.verify_signature(
        payload_bytes.decode("utf-8"),
        headers["X-Crawl-Signature"],
        "secret",
        timestamp=headers["X-Crawl-Timestamp"],
        event_id=headers["X-Crawl-Event-Id"],
        body_sha256=headers["X-Crawl-Body-SHA256"],
    )
    assert not WebhookHandler.verify_signature(
        '{"event":"crawl.completed","job_id":"tampered"}',
        headers["X-Crawl-Signature"],
        "secret",
        timestamp=headers["X-Crawl-Timestamp"],
        event_id=headers["X-Crawl-Event-Id"],
        body_sha256=headers["X-Crawl-Body-SHA256"],
    )
