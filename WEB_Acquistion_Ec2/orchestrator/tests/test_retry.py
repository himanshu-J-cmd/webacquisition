import pytest
from unittest.mock import AsyncMock
from orchestrator.services.retry import TokenRefreshService


@pytest.mark.asyncio
async def test_first_auth_failure_allows_retry():
    redis = AsyncMock()
    svc = TokenRefreshService(redis, secrets_loader=None)
    should_retry = await svc.handle_auth_failure("example.com")
    assert should_retry is True


@pytest.mark.asyncio
async def test_second_auth_failure_stops_retry():
    redis = AsyncMock()
    svc = TokenRefreshService(redis, secrets_loader=None)
    await svc.handle_auth_failure("example.com")
    should_retry = await svc.handle_auth_failure("example.com")
    assert should_retry is False


@pytest.mark.asyncio
async def test_get_token_decodes_bytes():
    redis = AsyncMock()
    redis.get.return_value = b"my-token"
    svc = TokenRefreshService(redis, secrets_loader=None)
    token = await svc.get_token("example.com")
    assert token == "my-token"
