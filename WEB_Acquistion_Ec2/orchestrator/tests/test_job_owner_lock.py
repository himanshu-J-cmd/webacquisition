import pytest

from shared.exceptions import JobOwnerActiveError
from orchestrator.services.job_owner_lock import JobOwnerLock


class FakeRedis:
    def __init__(self):
        self._data: dict[str, str] = {}
        self._ttl: dict[str, int] = {}

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self._data:
            return False
        self._data[key] = value
        if ex is not None:
            self._ttl[key] = ex
        return True

    async def get(self, key):
        return self._data.get(key)

    async def delete(self, key):
        self._data.pop(key, None)
        self._ttl.pop(key, None)
        return 1

    async def expire(self, key, ttl):
        if key in self._data:
            self._ttl[key] = ttl
            return True
        return False


@pytest.mark.asyncio
async def test_claim_blocks_second_crawl_same_owner():
    lock = JobOwnerLock(FakeRedis(), ttl_seconds=60)
    await lock.claim("crawl", "job-1", url="https://kiatechinfo.snapon.com/", username="content26")
    with pytest.raises(JobOwnerActiveError) as exc:
        await lock.claim("crawl", "job-2", url="https://kiatechinfo.snapon.com/other", username="content26")
    assert exc.value.holder_job_id == "job-1"
    assert exc.value.domain == "kiatechinfo.snapon.com"
    assert exc.value.username == "content26"
    assert exc.value.kind == "crawl"


@pytest.mark.asyncio
async def test_different_username_allowed():
    lock = JobOwnerLock(FakeRedis(), ttl_seconds=60)
    await lock.claim("crawl", "job-1", url="https://kiatechinfo.snapon.com/", username="user-a")
    await lock.claim("crawl", "job-2", url="https://kiatechinfo.snapon.com/", username="user-b")


@pytest.mark.asyncio
async def test_crawl_and_discover_locks_are_independent():
    lock = JobOwnerLock(FakeRedis(), ttl_seconds=60)
    await lock.claim("crawl", "c1", url="https://example.com/", username="u1")
    await lock.claim("discover", "d1", url="https://example.com/", username="u1")


@pytest.mark.asyncio
async def test_release_allows_reclaim():
    lock = JobOwnerLock(FakeRedis(), ttl_seconds=60)
    await lock.claim("discover", "d1", url="https://example.com/", username="u1")
    assert await lock.release("discover", "d1") is True
    await lock.claim("discover", "d2", url="https://example.com/", username="u1")
