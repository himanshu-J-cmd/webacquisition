import pytest
import pytest_asyncio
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

    test_settings = OrchestratorSettings(
        redis_url="redis://localhost:6379/0",
        jwt_secret_key="test-secret-key-32-chars-minimum-len",
        hmac_secret="test-hmac-secret-32-chars-minimum-len",
        encryption_key="test-encryption-key-32-chars-minimum",
    )
    test_app = create_app(test_settings)
    redis_client = InMemoryRedisClient()
    test_app.state.settings = test_settings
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
    yield test_app


@pytest.mark.asyncio
async def test_audit_logs_endpoint(app):
    """GET /api/v1/audit/logs (with auth) → 200."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token first
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        # Request audit logs
        response = await client.get(
            "/api/v1/audit/logs",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        data = response.json()
        assert "records" in data
        assert "total" in data
        assert "offset" in data
        assert "limit" in data


@pytest.mark.asyncio
async def test_audit_logs_require_auth(app):
    """GET /api/v1/audit/logs without auth → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/audit/logs")
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_audit_verify_endpoint(app):
    """GET /api/v1/audit/verify (with auth) → 200, {integrity: bool}."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token first
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        # Verify chain
        response = await client.get(
            "/api/v1/audit/verify",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        data = response.json()
        assert "integrity" in data
        assert isinstance(data["integrity"], bool)
        assert "checked_at" in data
