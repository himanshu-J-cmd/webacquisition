import pytest
import asyncio
import json
import jwt
from pydantic import ValidationError
from orchestrator.config import OrchestratorSettings
from orchestrator.enterprise.auth_engine import AuthEngine, Role, Permission
from orchestrator.enterprise.audit_logger import AuditLogger
from orchestrator.enterprise.policy_engine import PolicyEngine
from orchestrator.enterprise.pii_scrubber import PIIScrubber, EntityType, HandlingMode
from orchestrator.enterprise.network_guard import NetworkGuard
from orchestrator.enterprise.storage_security import StorageSecurity
from orchestrator.kms.local import LocalKMSClient
from orchestrator.services.in_memory_store import InMemoryRedisClient


STRONG_SECRET_A = "test-jwt-secret-key-32-chars-minimum-a"
STRONG_SECRET_B = "test-hmac-secret-key-32-chars-minimum-b"
STRONG_SECRET_C = "test-encryption-key-32-chars-minimum-c"


class MockRedis:
    """In-memory mock Redis for testing."""

    def __init__(self):
        self._store = {}
        self._lists = {}
        self._expiry = {}

    async def set(self, key, value, ex=None):
        self._store[key] = value
        if ex is not None:
            self._expiry[key] = ex
        else:
            self._expiry.pop(key, None)

    async def get(self, key):
        return self._store.get(key)

    async def delete(self, *keys):
        for key in keys:
            self._store.pop(key, None)
            self._lists.pop(key, None)
            self._expiry.pop(key, None)
        return len(keys)

    async def exists(self, key):
        return key in self._store or key in self._lists

    async def incr(self, key):
        self._store[key] = self._store.get(key, 0) + 1
        return self._store[key]

    async def incrby(self, key, amount):
        self._store[key] = self._store.get(key, 0) + amount
        return self._store[key]

    async def keys(self, pattern):
        # Simple pattern matching
        import fnmatch
        return [k for k in self._store.keys() if fnmatch.fnmatch(k, pattern)]

    async def expire(self, key, seconds):
        if key in self._store or key in self._lists:
            self._expiry[key] = seconds
            return True
        return False

    async def lpush(self, key, *values):
        """Push values to the head of a list."""
        if key not in self._lists:
            self._lists[key] = []
        for v in reversed(values):
            self._lists[key].insert(0, v)
        return len(self._lists[key])

    async def lrange(self, key, start, stop):
        """Get range of elements from list."""
        if key not in self._lists:
            return []
        lst = self._lists[key]
        if stop == -1:
            return lst[start:]
        return lst[start:stop + 1]

    async def llen(self, key):
        """Get length of list."""
        return len(self._lists.get(key, []))

    async def ping(self):
        return True


def test_production_config_rejects_empty_bootstrap_passwords():
    """Production mode must fail fast instead of bootstrapping empty local users."""
    with pytest.raises(ValidationError):
        OrchestratorSettings(
            environment="production",
            jwt_secret_key=STRONG_SECRET_A,
            hmac_secret=STRONG_SECRET_B,
            encryption_key=STRONG_SECRET_C,
            operator_password="",
            admin_password="strong-admin-password",
            jwt_key_id="prod-hs256-2026-05",
            allowed_domains=["example.com"],
            metrics_auth_required=True,
        )


def test_production_config_rejects_default_jwt_key_id():
    """Production JWTs need a deploy-specific key id for rotation/auditability."""
    with pytest.raises(ValidationError):
        OrchestratorSettings(
            environment="production",
            jwt_secret_key=STRONG_SECRET_A,
            hmac_secret=STRONG_SECRET_B,
            encryption_key=STRONG_SECRET_C,
            operator_password="strong-operator-password",
            admin_password="strong-admin-password",
            allowed_domains=["example.com"],
            metrics_auth_required=True,
        )


# ============================================================================
# Auth Engine Tests
# ============================================================================

@pytest.mark.asyncio
async def test_auth_create_tokens():
    """Test JWT token creation and verification."""
    redis = MockRedis()
    auth = AuthEngine(redis, STRONG_SECRET_A)

    access_token, refresh_token = await auth.create_tokens("user123", "alice", Role.OPERATOR)

    assert access_token is not None
    assert refresh_token is not None
    assert isinstance(access_token, str)
    assert isinstance(refresh_token, str)


@pytest.mark.asyncio
async def test_auth_tokens_include_enterprise_claims():
    """JWTs include and enforce issuer, audience, and key-id metadata."""
    redis = MockRedis()
    auth = AuthEngine(
        redis,
        STRONG_SECRET_A,
        issuer="issuer-a",
        audience="audience-a",
        key_id="kid-a",
    )

    access_token, _ = await auth.create_tokens("user123", "alice", Role.OPERATOR)
    header = jwt.get_unverified_header(access_token)
    assert header["kid"] == "kid-a"

    payload = await auth.verify_token(access_token)
    assert payload.iss == "issuer-a"
    assert payload.aud == "audience-a"

    wrong_audience = AuthEngine(
        redis,
        STRONG_SECRET_A,
        issuer="issuer-a",
        audience="audience-b",
        key_id="kid-a",
    )
    with pytest.raises(ValueError, match="Invalid token"):
        await wrong_audience.verify_token(access_token)


@pytest.mark.asyncio
async def test_auth_rbac_permissions():
    """Test RBAC permission enforcement."""
    redis = MockRedis()
    auth = AuthEngine(redis, STRONG_SECRET_A)

    # Admin has all permissions
    admin_token, _ = await auth.create_tokens("admin1", "admin", Role.ADMIN)
    assert await auth.has_permission(admin_token, Permission.SYSTEM_ADMIN)

    # Analyst has limited permissions
    analyst_token, _ = await auth.create_tokens("analyst1", "analyst", Role.ANALYST)
    assert await auth.has_permission(analyst_token, Permission.CRAWL_READ)
    assert not await auth.has_permission(analyst_token, Permission.CRAWL_WRITE)


@pytest.mark.asyncio
async def test_auth_brute_force_protection():
    """Test exponential backoff on failed auth."""
    redis = MockRedis()
    auth = AuthEngine(redis, STRONG_SECRET_A)

    username = "testuser"

    # Simulate 5 failed attempts
    for _ in range(5):
        await auth.track_failed_auth(username)

    # User should be blocked
    assert await auth.is_auth_blocked(username)


@pytest.mark.asyncio
async def test_in_memory_auth_attempt_reservation_is_atomic():
    """Local fallback enforces the same five-attempt limit as Redis Lua."""
    redis = InMemoryRedisClient(persist=False)
    auth = AuthEngine(redis, STRONG_SECRET_A)

    results = await asyncio.gather(
        *(auth.reserve_auth_attempt("testuser") for _ in range(6))
    )

    assert results.count(True) == 5
    assert results.count(False) == 1
    assert await redis.get("failed_auth:testuser") == 6


@pytest.mark.asyncio
async def test_auth_token_revocation():
    """Test token revocation (logout)."""
    redis = MockRedis()
    auth = AuthEngine(redis, STRONG_SECRET_A)

    access_token, _ = await auth.create_tokens("user123", "alice", Role.OPERATOR)

    # Revoke token
    revoked = await auth.revoke_token(access_token)
    assert revoked is True


# ============================================================================
# Policy Engine Tests
# ============================================================================

@pytest.mark.asyncio
async def test_policy_engine_domain_allowlist():
    """Test domain allowlist matching."""
    redis = MockRedis()
    policy = PolicyEngine(
        redis,
        allowed_domains=["example.com", "*.example.com", "^.*\\.trusted\\.com$"],
    )

    # Exact match
    decision = await policy.check_url_policy("https://example.com/page")
    assert decision.allowed is True

    # Glob match
    decision = await policy.check_url_policy("https://sub.example.com/page")
    assert decision.allowed is True

    # Not allowed
    decision = await policy.check_url_policy("https://evil.com/page")
    assert decision.allowed is False


@pytest.mark.asyncio
async def test_policy_engine_robots_parsing():
    """Test robots.txt parsing."""
    redis = MockRedis()
    policy = PolicyEngine(redis, allowed_domains=["*"])

    robots_content = """
    User-Agent: *
    Disallow: /admin/
    Disallow: /private/
    Crawl-delay: 2
    """

    disallowed, crawl_delay = policy._parse_robots_txt(robots_content)

    assert "/admin/" in disallowed
    assert "/private/" in disallowed
    assert crawl_delay == 2


# ============================================================================
# PII Scrubber Tests
# ============================================================================

@pytest.mark.asyncio
async def test_pii_detection_email():
    """Test email detection."""
    scrubber = PIIScrubber()
    text = "Contact us at support@example.com"

    matches, count = scrubber.detect_pii(text)

    assert count == 1
    assert matches[0].entity_type == EntityType.EMAIL.value


@pytest.mark.asyncio
async def test_pii_detection_phone():
    """Test phone number detection."""
    scrubber = PIIScrubber()
    text = "Call (555) 123-4567 for support"

    matches, count = scrubber.detect_pii(text)

    assert count == 1
    assert matches[0].entity_type == EntityType.PHONE.value


@pytest.mark.asyncio
async def test_pii_scrubbing_redact():
    """Test PII redaction mode."""
    scrubber = PIIScrubber(
        handling_config={EntityType.EMAIL: HandlingMode.REDACT}
    )
    text = "Email: alice@example.com"

    scrubbed, counts, gdpr_flag = scrubber.scrub_text(text)

    assert "[REDACTED]" in scrubbed
    assert "alice@example.com" not in scrubbed


@pytest.mark.asyncio
async def test_pii_scrubbing_hash():
    """Test PII hashing mode."""
    scrubber = PIIScrubber(
        handling_config={EntityType.EMAIL: HandlingMode.HASH}
    )
    text = "Email: alice@example.com"

    scrubbed, counts, gdpr_flag = scrubber.scrub_text(text)

    assert "[HASH:" in scrubbed
    assert "alice@example.com" not in scrubbed


@pytest.mark.asyncio
async def test_pii_scrubbing_drop():
    """Test PII drop mode."""
    scrubber = PIIScrubber(
        handling_config={EntityType.CREDIT_CARD: HandlingMode.DROP}
    )
    # Use a valid test credit card that passes Luhn validation
    text = "Payment: 4532015112830366"

    scrubbed, counts, gdpr_flag = scrubber.scrub_text(text)

    assert "4532" not in scrubbed
    assert counts.get(EntityType.CREDIT_CARD.value, 0) > 0


@pytest.mark.asyncio
async def test_pii_gdpr_flag():
    """Test GDPR flag on high PII count."""
    scrubber = PIIScrubber(pii_threshold=2)
    text = "Emails: alice@example.com, bob@example.com, charlie@example.com"

    matches, count = scrubber.detect_pii(text)
    scrubbed, counts, gdpr_flag = scrubber.scrub_text(text)

    assert gdpr_flag is True


@pytest.mark.asyncio
async def test_pii_scrubbing_preserves_svg_matrix_transforms():
    """SVG matrix coordinates must not be corrupted by phone detection."""
    scrubber = PIIScrubber()
    text = (
        '<text transform="matrix(1 0 0 1 553.1738 146.8032)">CL-8</text>'
        '<image transform="matrix(0.4664 0 0 0.4664 432.0781 83.2448)"/>'
        'Contact: (555) 123-4567'
    )

    scrubbed, counts, gdpr_flag = scrubber.scrub_text(text)

    assert 'transform="matrix(1 0 0 1 553.1738 146.8032)"' in scrubbed
    assert 'transform="matrix(0.4664 0 0 0.4664 432.0781 83.2448)"' in scrubbed
    assert "[REDACTED]" in scrubbed
    assert "(555) 123-4567" not in scrubbed
    assert counts.get(EntityType.PHONE.value, 0) == 1


@pytest.mark.asyncio
async def test_pii_detection_ignores_svg_decimal_fragments():
    """Decimal fragments in coordinates are not treated as phone numbers."""
    scrubber = PIIScrubber()
    text = "matrix(1 0 0 1 553.1738 146.8032)"

    matches, count = scrubber.detect_pii(text)

    assert count == 0


# ============================================================================
# Network Guard Tests (SSRF)
# ============================================================================

@pytest.mark.asyncio
async def test_network_guard_private_ip_blocking():
    """Test SSRF protection against private IPs."""
    redis = MockRedis()
    guard = NetworkGuard(redis)

    # 127.0.0.1 is private (loopback)
    assert guard._is_private_ip("127.0.0.1") is True

    # 192.168.1.1 is private (RFC 1918)
    assert guard._is_private_ip("192.168.1.1") is True

    # 8.8.8.8 is public
    assert guard._is_private_ip("8.8.8.8") is False


@pytest.mark.asyncio
async def test_network_guard_ipv6_private():
    """Test IPv6 private address blocking."""
    redis = MockRedis()
    guard = NetworkGuard(redis)

    # IPv6 loopback
    assert guard._is_private_ip("::1") is True

    # IPv6 link-local
    assert guard._is_private_ip("fe80::1") is True


# ============================================================================
# Storage Security Tests
# ============================================================================

@pytest.mark.asyncio
async def test_storage_security_encrypt_decrypt():
    """Test AES-256-GCM encryption."""
    kms_client = LocalKMSClient("test-password")
    storage = StorageSecurity(kms_client=kms_client, encryption_key="test-password")

    plaintext = "Sensitive data"
    plaintext_key, _ = await kms_client.generate_data_key()
    encrypted = storage.encrypt_data(plaintext, plaintext_key)

    assert "ciphertext" in encrypted
    assert "iv" in encrypted
    assert "tag" in encrypted

    # Decrypt
    decrypted = storage.decrypt_data(encrypted, plaintext_key)
    assert decrypted == plaintext


@pytest.mark.asyncio
async def test_storage_security_document_encryption():
    """Test document-level encryption."""
    kms_client = LocalKMSClient("test-password")
    storage = StorageSecurity(kms_client=kms_client, encryption_key="test-password")

    doc = {
        "job_id": "job123",
        "url": "https://example.com",
        "data": {"title": "Page Title"},
    }

    encrypted_doc = await storage.encrypt_document(doc)

    assert "ciphertext" in encrypted_doc
    assert "metadata" in encrypted_doc

    # Decrypt
    decrypted_doc = await storage.decrypt_document(encrypted_doc)
    assert decrypted_doc["job_id"] == "job123"


@pytest.mark.asyncio
async def test_storage_security_manifest():
    """Test manifest hash computation."""
    kms_client = LocalKMSClient("test-password")
    storage = StorageSecurity(kms_client=kms_client, encryption_key="test-password")

    data = {"file1": "content1", "file2": "content2"}
    hash1 = storage.compute_manifest_hash(data)

    # Same data should produce same hash
    hash2 = storage.compute_manifest_hash(data)
    assert hash1 == hash2

    # Different data should produce different hash
    data["file3"] = "content3"
    hash3 = storage.compute_manifest_hash(data)
    assert hash1 != hash3


@pytest.mark.asyncio
async def test_l1_cache_never_encrypts_even_when_requested(tmp_path):
    """L1 HTML cache is always plaintext."""
    from orchestrator.cache.l1_cache import L1Cache
    from orchestrator.cache.backends.local_fs import LocalFSBackend
    from shared.types import ExtractedDocument

    kms_client = LocalKMSClient("test-password")
    storage = StorageSecurity(kms_client=kms_client, encryption_key="test-password")
    cache = L1Cache(LocalFSBackend(str(tmp_path)), storage_security=storage, encrypt=True)
    doc = ExtractedDocument(
        markdown="Contact test@example.com",
        html=None,
        source_url="https://example.com",
        fetched_at="now",
    )

    await cache.set("https://example.com", {"formats": ["markdown"]}, [], doc)
    raw_files = list(tmp_path.glob("*.cache"))
    assert raw_files
    raw = raw_files[0].read_text()
    assert "test@example.com" in raw
    assert "_encrypted_cache" not in raw

    cached = await cache.get("https://example.com", {"formats": ["markdown"]}, [])
    assert cached.markdown == "Contact test@example.com"


# ============================================================================
# Audit Logger Tests
# ============================================================================

def _audit(redis, tmp_path, **kwargs):
    from orchestrator.cache.backends.local_fs import LocalFSBackend
    return AuditLogger(
        redis,
        "test-hmac-secret",
        durable_store=LocalFSBackend(base_dir=str(tmp_path / "l1")),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_audit_logger_crawl_job(tmp_path):
    """Test crawl job audit logging."""
    redis = MockRedis()
    audit = _audit(redis, tmp_path)

    entry_hash = await audit.log_crawl_job(
        job_id="job123",
        user_id="user1",
        username="alice",
        target_url="https://example.com",
        config_hash="abc123",
        exit_status="completed",
    )

    assert entry_hash is not None
    assert redis._store.get("audit:entry:1") is None

    # Retrieve record by sequence number (first entry is at sequence 1)
    record = await audit.get_audit_record("audit:entry:1")
    assert record is not None
    assert record["username"] == "alice"
    assert record["job_id"] == "job123"


@pytest.mark.asyncio
async def test_audit_logger_exports_jsonl_evidence(tmp_path):
    """Audit logger writes external JSONL evidence when SIEM file sink is configured."""
    redis = MockRedis()
    audit_path = tmp_path / "audit.jsonl"
    audit = _audit(redis, tmp_path, siem_endpoint=f"file://{audit_path}")

    await audit.log_user_action(
        action="login",
        user_id="user1",
        username="alice",
        resource="/auth/token",
    )

    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    exported = json.loads(lines[0])
    assert exported["event_type"] == "admin_action"
    assert exported["audit_export_hash"]
    assert exported["exported_at"]


@pytest.mark.asyncio
async def test_audit_logger_chain_integrity(tmp_path):
    """Test HMAC chain integrity."""
    redis = MockRedis()
    audit = _audit(redis, tmp_path)

    await audit.log_crawl_job("job1", "user1", "alice", "https://example.com", "abc")
    await audit.log_crawl_job("job2", "user1", "alice", "https://example.com", "def")

    integrity_ok = await audit.verify_chain_integrity()
    assert integrity_ok is True


@pytest.mark.asyncio
async def test_audit_logger_no_redis_entry_bodies(tmp_path):
    """Entry bodies land under audit/ on L1 only — never retained in Redis."""
    redis = MockRedis()
    audit = _audit(redis, tmp_path, retention_days=90)

    await audit.log_crawl_job(
        job_id="job-durable",
        user_id="user1",
        username="alice",
        target_url="https://example.com",
        config_hash="abc123",
        exit_status="completed",
    )

    assert not any(k.startswith("audit:entry:") for k in redis._store)
    assert (tmp_path / "l1" / "audit" / "entry" / "1.json").exists()
    record = await audit.get_audit_record("audit:entry:1")
    assert record is not None
    assert record["job_id"] == "job-durable"
    assert await audit.verify_chain_integrity() is True

    ttl = 90 * 86400
    assert redis._expiry["audit:sequence"] == ttl
    assert redis._expiry["audit:prior_hash:global"] == ttl
    assert redis._expiry["audit:index:job:job-durable"] == ttl
    assert redis._expiry["audit:index:user:user1"] == ttl


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
