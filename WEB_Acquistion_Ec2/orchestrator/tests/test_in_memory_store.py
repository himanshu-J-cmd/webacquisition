import time
from pathlib import Path

import pytest

from orchestrator.services.in_memory_store import InMemoryRedisClient


@pytest.mark.asyncio
async def test_in_memory_redis_primitives(tmp_path):
    store = InMemoryRedisClient(persist=True, persist_file=tmp_path / "r.json")
    assert await store.set("k", b"v", nx=True) is True
    assert await store.set("k", b"v2", nx=True) is None
    assert await store.get("k") == b"v"
    assert await store.exists("k")
    assert await store.ttl("k") == -1
    await store.set("exp", b"t", ex=60)
    assert await store.ttl("exp") > 0
    await store.expire("exp", 1)
    store._expiry["exp"] = time.time() - 1
    assert await store.get("exp") is None
    assert await store.incr("n") == 1
    assert await store.incrby("n", 4) == 5
    assert await store.hset("h", mapping={"a": 1}, b=2) == 2
    assert await store.hget("h", "a") == 1
    assert (await store.hgetall("h"))["b"] == 2
    assert await store.hincrby("h", "a", 3) == 4
    await store.lpush("lst", "one", "two")
    assert await store.llen("lst") == 2
    assert await store.lrange("lst", 0, -1)
    assert await store.lrange("lst", 0, 0)
    assert await store.keys("l*")
    assert await store.keys("*")
    assert await store.delete("lst") == 1
    assert await store.expire("missing", 1) == 0
    assert await store.ttl("missing") == -2
    assert await store.ping() is True
    await store.aclose()
    await store.close()
    reloaded = InMemoryRedisClient(persist=True, persist_file=tmp_path / "r.json")
    assert await reloaded.get("k") in (b"v", "v")


@pytest.mark.asyncio
async def test_hash_and_list_expiry():
    store = InMemoryRedisClient(persist=False)
    await store.hset("h", mapping={"a": 1})
    await store.lpush("lst", "x")
    store._expiry["h"] = time.time() - 1
    store._expiry["lst"] = time.time() - 1
    assert await store.hgetall("h") == {}
    assert await store.hget("h", "a") is None
    assert await store.lrange("lst", 0, -1) == []
    assert await store.llen("lst") == 0
    store._expiry["gone"] = time.time() - 1
    assert await store.exists("gone") is False


@pytest.mark.asyncio
async def test_reserve_auth_attempt_limit_and_window_reset():
    store = InMemoryRedisClient(persist=False)
    key = "failed_auth:ci-user"

    assert await store.reserve_auth_attempt(key, window_seconds=60, attempt_limit=2) is True
    assert await store.reserve_auth_attempt(key, window_seconds=60, attempt_limit=2) is True
    assert await store.reserve_auth_attempt(key, window_seconds=60, attempt_limit=2) is False
    assert await store.get(key) == 3

    store._expiry[key] = time.time() - 1
    assert await store.reserve_auth_attempt(key, window_seconds=60, attempt_limit=2) is True
    assert await store.get(key) == 1
