"""Tests for audit chain redesign using global sequence counter."""
import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from orchestrator.enterprise import AuditLogger


@pytest_asyncio.fixture
async def redis_client():
    """Create a test Redis client.

    Uses REDIS_URL environment variable if set (Docker), else localhost for local testing.
    """
    import os
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/1")
    client = aioredis.from_url(redis_url, decode_responses=True)
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture
def audit_logger(redis_client, tmp_path):
    """Create an AuditLogger instance (bodies on local L1, not Redis)."""
    from orchestrator.cache.backends.local_fs import LocalFSBackend

    return AuditLogger(
        redis_client=redis_client,
        hmac_secret="test-secret",
        durable_store=LocalFSBackend(base_dir=str(tmp_path / "l1")),
        siem_endpoint=None,
        retention_days=90,
    )


@pytest.mark.asyncio
async def test_single_page_crawl_audit_trail(redis_client, audit_logger):
    """Single-page crawl creates one audit entry with sequence number 1."""
    job_id = "job-001"
    user_id = "user-1"
    username = "operator"

    hash1 = await audit_logger.log_crawl_job(
        job_id=job_id,
        user_id=user_id,
        username=username,
        target_url="https://example.com",
        config_hash="config-hash-1",
        page_number=1,
        exit_status="page_completed",
    )

    # Verify entry was stored at sequence 1
    entry1 = await audit_logger.get_audit_record("audit:entry:1")
    assert entry1 is not None
    assert entry1["sequence"] == 1
    assert entry1["page_number"] == 1
    assert entry1["job_id"] == job_id
    assert entry1["username"] == username
    assert entry1["entry_hash"] == hash1
    assert entry1["prior_hash"] == ""  # First entry has no prior hash


@pytest.mark.asyncio
async def test_multi_page_crawl_audit_trail(redis_client, audit_logger):
    """Multi-page crawl preserves all pages in order with unbroken HMAC chain."""
    job_id = "job-002"
    user_id = "user-1"
    username = "operator"

    # Log 3 pages of a crawl
    hash1 = await audit_logger.log_crawl_job(
        job_id=job_id,
        user_id=user_id,
        username=username,
        target_url="https://example.com/page1",
        config_hash="config-hash-1",
        page_number=1,
        exit_status="page_completed",
    )

    hash2 = await audit_logger.log_crawl_job(
        job_id=job_id,
        user_id=user_id,
        username=username,
        target_url="https://example.com/page2",
        config_hash="config-hash-2",
        page_number=2,
        exit_status="page_completed",
    )

    hash3 = await audit_logger.log_crawl_job(
        job_id=job_id,
        user_id=user_id,
        username=username,
        target_url="https://example.com/page3",
        config_hash="config-hash-3",
        page_number=3,
        exit_status="page_completed",
    )

    # Verify all three entries exist at correct sequences
    entry1 = await audit_logger.get_audit_record("audit:entry:1")
    entry2 = await audit_logger.get_audit_record("audit:entry:2")
    entry3 = await audit_logger.get_audit_record("audit:entry:3")

    assert entry1["sequence"] == 1
    assert entry2["sequence"] == 2
    assert entry3["sequence"] == 3

    # Verify HMAC chain is unbroken
    assert entry1["prior_hash"] == ""
    assert entry1["entry_hash"] == hash1

    assert entry2["prior_hash"] == hash1
    assert entry2["entry_hash"] == hash2

    assert entry3["prior_hash"] == hash2
    assert entry3["entry_hash"] == hash3


@pytest.mark.asyncio
async def test_audit_chain_integrity_verification(redis_client, audit_logger):
    """Chain integrity verification succeeds when all entries are in order."""
    job_id = "job-003"
    user_id = "user-1"

    # Log 3 pages
    for i in range(1, 4):
        await audit_logger.log_crawl_job(
            job_id=job_id,
            user_id=user_id,
            username="operator",
            target_url=f"https://example.com/page{i}",
            config_hash=f"config-hash-{i}",
            page_number=i,
            exit_status="page_completed",
        )

    # Verify chain integrity
    integrity_ok = await audit_logger.verify_chain_integrity()
    assert integrity_ok is True


@pytest.mark.asyncio
async def test_audit_chain_integrity_detection(redis_client, audit_logger):
    """Chain integrity verification fails when an entry is tampered with."""
    job_id = "job-004"
    user_id = "user-1"

    # Log 3 pages
    for i in range(1, 4):
        await audit_logger.log_crawl_job(
            job_id=job_id,
            user_id=user_id,
            username="operator",
            target_url=f"https://example.com/page{i}",
            config_hash=f"config-hash-{i}",
            page_number=i,
            exit_status="page_completed",
        )

    # Tamper with entry 2 in durable store (change its prior_hash)
    import json
    entry2 = await audit_logger.get_audit_record("audit:entry:2")
    entry2["prior_hash"] = "tampered-hash"
    await audit_logger._durable.set(
        "audit/entry/2.json",
        json.dumps(entry2).encode(),
        ttl=90 * 86400,
    )

    # Verify chain integrity fails
    integrity_ok = await audit_logger.verify_chain_integrity()
    assert integrity_ok is False


@pytest.mark.asyncio
async def test_get_logs_for_job(redis_client, audit_logger):
    """Retrieve all audit entries for a specific job."""
    job_id = "job-005"
    user_id = "user-1"

    # Log 3 pages
    for i in range(1, 4):
        await audit_logger.log_crawl_job(
            job_id=job_id,
            user_id=user_id,
            username="operator",
            target_url=f"https://example.com/page{i}",
            config_hash=f"config-hash-{i}",
            page_number=i,
            exit_status="page_completed",
        )

    # Also log pages for a different job (should not appear in results)
    other_job_id = "job-006"
    for i in range(1, 2):
        await audit_logger.log_crawl_job(
            job_id=other_job_id,
            user_id=user_id,
            username="operator",
            target_url="https://other.com",
            config_hash="other-hash",
            page_number=i,
            exit_status="page_completed",
        )

    # Retrieve logs for job_id
    result = await audit_logger.get_logs_for_job(job_id)
    assert result["job_id"] == job_id
    assert result["total"] == 3
    assert len(result["logs"]) == 3
    assert all(log["job_id"] == job_id for log in result["logs"])


@pytest.mark.asyncio
async def test_get_all_logs_ordered_by_sequence(redis_client, audit_logger):
    """Get all logs returns entries in global sequence order."""
    # Log entries for two different jobs (interleaved in time)
    job1 = "job-007"
    job2 = "job-008"
    user_id = "user-1"

    # Job 1, page 1
    await audit_logger.log_crawl_job(
        job_id=job1,
        user_id=user_id,
        username="operator",
        target_url="https://example.com/1",
        config_hash="hash1",
        page_number=1,
        exit_status="page_completed",
    )

    # Job 2, page 1
    await audit_logger.log_crawl_job(
        job_id=job2,
        user_id=user_id,
        username="operator",
        target_url="https://other.com/1",
        config_hash="hash2",
        page_number=1,
        exit_status="page_completed",
    )

    # Job 1, page 2
    await audit_logger.log_crawl_job(
        job_id=job1,
        user_id=user_id,
        username="operator",
        target_url="https://example.com/2",
        config_hash="hash3",
        page_number=2,
        exit_status="page_completed",
    )

    # Retrieve all logs
    result = await audit_logger.get_all_logs(limit=10, offset=0)
    assert result["total"] == 3
    assert len(result["logs"]) == 3

    # Verify sequence order (1, 2, 3)
    assert result["logs"][0]["sequence"] == 1
    assert result["logs"][1]["sequence"] == 2
    assert result["logs"][2]["sequence"] == 3

    # Verify they are still linked correctly
    assert result["logs"][0]["prior_hash"] == ""
    assert result["logs"][1]["prior_hash"] == result["logs"][0]["entry_hash"]
    assert result["logs"][2]["prior_hash"] == result["logs"][1]["entry_hash"]


@pytest.mark.asyncio
async def test_admin_action_logging(redis_client, audit_logger):
    """Admin actions are also logged in global sequence order."""
    user_id = "admin-1"

    # Log a crawl first
    await audit_logger.log_crawl_job(
        job_id="job-009",
        user_id=user_id,
        username="admin",
        target_url="https://example.com",
        config_hash="hash1",
        page_number=1,
        exit_status="page_completed",
    )

    # Log an admin action
    await audit_logger.log_user_action(
        action="unlock_domain",
        user_id=user_id,
        username="admin",
        resource="example.com",
        result="success",
    )

    # Both should be in global sequence order
    result = await audit_logger.get_all_logs(limit=10, offset=0)
    assert result["total"] == 2
    assert result["logs"][0]["event_type"] == "crawl_job"
    assert result["logs"][0]["sequence"] == 1
    assert result["logs"][1]["event_type"] == "admin_action"
    assert result["logs"][1]["sequence"] == 2


@pytest.mark.asyncio
async def test_pagination(redis_client, audit_logger):
    """Pagination works correctly with global sequence order."""
    job_id = "job-010"
    user_id = "user-1"

    # Log 10 pages
    for i in range(1, 11):
        await audit_logger.log_crawl_job(
            job_id=job_id,
            user_id=user_id,
            username="operator",
            target_url=f"https://example.com/{i}",
            config_hash=f"hash-{i}",
            page_number=i,
            exit_status="page_completed",
        )

    # Get first 5 (offset=0, limit=5)
    page1 = await audit_logger.get_all_logs(limit=5, offset=0)
    assert len(page1["logs"]) == 5
    assert page1["logs"][0]["sequence"] == 1
    assert page1["logs"][4]["sequence"] == 5

    # Get next 5 (offset=5, limit=5)
    page2 = await audit_logger.get_all_logs(limit=5, offset=5)
    assert len(page2["logs"]) == 5
    assert page2["logs"][0]["sequence"] == 6
    assert page2["logs"][4]["sequence"] == 10

    # Total count consistent
    assert page1["total"] == 10
    assert page2["total"] == 10
