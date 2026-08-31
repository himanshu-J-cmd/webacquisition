import pytest

from orchestrator.services.in_memory_store import InMemoryRedisClient
from platform_api.services.key_store import KeyStore

ADMIN_KEY = "3f78ddf7f3064516bec7ff6c1b224e5a"


@pytest.fixture
def key_store():
    return KeyStore(InMemoryRedisClient(persist=False), default_quota=1000)


@pytest.mark.asyncio
async def test_seed_creates_admin_key(key_store):
    created = await key_store.seed(ADMIN_KEY, quota=10_000_000, is_admin=True)
    assert created is True
    assert await key_store.validate(ADMIN_KEY)
    assert await key_store.is_admin(ADMIN_KEY)


@pytest.mark.asyncio
async def test_seed_upgrades_existing_key_without_admin_flag(key_store):
    redis = key_store._redis
    await redis.hset(f"apikey:{ADMIN_KEY}", mapping={"quota": 1_000_000, "used": 0})

    created = await key_store.seed(ADMIN_KEY, quota=10_000_000, is_admin=True)
    assert created is False
    assert await key_store.is_admin(ADMIN_KEY)


@pytest.mark.asyncio
async def test_seed_does_not_clear_admin_flag_on_existing_admin(key_store):
    await key_store.seed(ADMIN_KEY, quota=10_000_000, is_admin=True)
    await key_store.increment_usage(ADMIN_KEY)

    created = await key_store.seed(ADMIN_KEY, quota=10_000_000, is_admin=True)
    assert created is False
    assert await key_store.is_admin(ADMIN_KEY)
    assert (await key_store.get_quota(ADMIN_KEY))["used"] == 1


@pytest.mark.asyncio
async def test_create_revoke_and_get_quota_empty(key_store):
    created = await key_store.create(quota=5)
    assert await key_store.validate(created)
    assert (await key_store.get_quota(created))["quota"] == 5
    assert await key_store.get_quota("missing") == {}
    assert await key_store.revoke(created) is True
    created2 = await key_store.create()
    assert created2
