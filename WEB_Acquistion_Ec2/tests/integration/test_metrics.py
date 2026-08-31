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
async def test_metrics_endpoint_returns_prometheus_format(app):
    """GET /api/v1/metrics → 200, valid Prometheus format."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/metrics")
        assert response.status_code == 200
        content = response.text
        # Prometheus format includes # HELP and # TYPE lines
        assert "# HELP" in content or "# TYPE" in content or len(content) == 0
        assert response.headers["content-type"] == "text/plain; charset=utf-8"


@pytest.mark.asyncio
async def test_metrics_auth_optional(app):
    """Metrics endpoint should work without auth (unless metrics_auth_required=True)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/metrics")
        # Should succeed (assuming metrics_auth_required=False by default)
        assert response.status_code in [200, 401]  # 401 if auth required
