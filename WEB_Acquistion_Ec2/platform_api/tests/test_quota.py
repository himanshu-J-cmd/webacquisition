import pytest
from platform_api.services.quota_store import QuotaStore
from platform_api.services.key_store import KeyStore
from shared.exceptions import QuotaExceededError
from unittest.mock import AsyncMock


@pytest.mark.asyncio
async def test_quota_exceeded_raises():
    key_store = AsyncMock(spec=KeyStore)
    key_store.get_quota.return_value = {"quota": 10, "used": 10}
    qs = QuotaStore(key_store)
    with pytest.raises(QuotaExceededError):
        await qs.check_and_increment("some-key")


@pytest.mark.asyncio
async def test_quota_within_limit_increments():
    key_store = AsyncMock(spec=KeyStore)
    key_store.get_quota.return_value = {"quota": 100, "used": 5}
    key_store.increment_usage.return_value = 6
    qs = QuotaStore(key_store)
    await qs.check_and_increment("some-key")
    key_store.increment_usage.assert_called_once_with("some-key")
