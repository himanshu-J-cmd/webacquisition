import hashlib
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

    # Manually initialize app.state (mimicking what the lifespan does)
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
async def test_auth_token_creation(app):
    """POST /auth/token → 200, returns access_token and refresh_token."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_crawl_without_auth_returns_401(app):
    """GET /crawl without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/crawl",
            json={"seed_url": "https://example.com", "max_pages": 1}
        )
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_crawl_with_auth_returns_202(app):
    """POST /crawl with valid token → 202, returns job_id."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        assert token_response.status_code == 200
        token = token_response.json()["access_token"]

        # Start crawl with auth
        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1}
        )
        assert response.status_code == 202
        data = response.json()
        assert "job_id" in data


@pytest.mark.asyncio
async def test_revoke_token(app):
    """POST /auth/revoke → 200."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        # Revoke token
        response = await client.post(
            "/auth/revoke",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        assert response.json()["revoked"] is True


@pytest.mark.asyncio
async def test_revoked_token_rejected(app):
    """After revoke, token should be rejected."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get token
        token_response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": "password"}
        )
        token = token_response.json()["access_token"]

        # Revoke token
        await client.post(
            "/auth/revoke",
            headers={"Authorization": f"Bearer {token}"}
        )

        # Try to use revoked token
        response = await client.post(
            "/crawl",
            headers={"Authorization": f"Bearer {token}"},
            json={"seed_url": "https://example.com", "max_pages": 1}
        )
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_bcrypt_migration_from_sha256(app):
    """Legacy SHA-256 password hashes are automatically migrated to bcrypt on next auth."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ctx = app.state

        # Seed a legacy SHA-256 hash directly into Redis
        legacy_password = "password"
        legacy_hash = hashlib.sha256(legacy_password.encode()).hexdigest()
        await ctx.redis.set("user:password:operator", legacy_hash, ex=86400*365)
        await ctx.redis.set("user:role:operator", "operator", ex=86400*365)

        # Verify we can authenticate with the legacy hash
        response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": legacy_password}
        )
        assert response.status_code == 200
        assert "access_token" in response.json()

        # Verify the hash was migrated to bcrypt (starts with $2b$)
        new_hash = await ctx.redis.get("user:password:operator")
        new_hash_str = new_hash.decode() if isinstance(new_hash, bytes) else new_hash
        assert new_hash_str.startswith("$2b$"), "Hash should be migrated to bcrypt format"
        assert new_hash_str != legacy_hash, "Hash should be different from legacy SHA-256"

        # Verify the new bcrypt hash also works
        response = await client.post(
            "/auth/token",
            json={"username": "operator", "password": legacy_password}
        )
        assert response.status_code == 200
