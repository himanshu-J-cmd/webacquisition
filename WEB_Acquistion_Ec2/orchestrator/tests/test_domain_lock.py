import pytest
from unittest.mock import AsyncMock
from orchestrator.services.domain_lock import DomainLockService
from shared.exceptions import DomainLockError


@pytest.mark.asyncio
async def test_acquire_succeeds_when_free():
    redis = AsyncMock()
    redis.set.return_value = True
    svc = DomainLockService(redis, ttl_seconds=60)
    await svc.acquire("example.com", "job-1")
    redis.set.assert_called_once()


@pytest.mark.asyncio
async def test_acquire_raises_409_when_locked():
    redis = AsyncMock()
    redis.set.return_value = None
    redis.get.return_value = b"job-already"
    svc = DomainLockService(redis, ttl_seconds=60)
    with pytest.raises(DomainLockError) as exc_info:
        await svc.acquire("example.com", "job-new")
    assert exc_info.value.holder_job_id == "job-already"
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_release_only_by_owner():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    result = await svc.release("example.com", "job-1")
    assert result is True
    redis.delete.assert_called_once()


@pytest.mark.asyncio
async def test_release_by_non_owner_returns_false():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    result = await svc.release("example.com", "job-2")
    assert result is False


@pytest.mark.asyncio
async def test_refresh_extends_lock_for_holder():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    assert await svc.refresh("example.com", "job-1") is True
    redis.expire.assert_called_once()


@pytest.mark.asyncio
async def test_refresh_by_non_owner_returns_false():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    assert await svc.refresh("example.com", "job-2") is False
