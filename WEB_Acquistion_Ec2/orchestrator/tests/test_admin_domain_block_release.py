import pytest
from unittest.mock import AsyncMock

from orchestrator.routers import status as status_router
from shared.domain_block import alert_sent_key, blocked_key


@pytest.mark.asyncio
async def test_force_release_clears_crawl_lock_and_domain_block():
    request = AsyncMock()
    request.app.state.domain_lock.force_release = AsyncMock(return_value=True)
    request.app.state.redis = AsyncMock()
    request.app.state.redis.delete = AsyncMock(return_value=1)

    await status_router.force_release_lock("example.com", request)

    request.app.state.domain_lock.force_release.assert_awaited_once_with("example.com")
    # Release clears both the domain block and the alert-dedup flag.
    assert request.app.state.redis.delete.await_count == 2
    request.app.state.redis.delete.assert_any_await(blocked_key("example.com"))
    request.app.state.redis.delete.assert_any_await(alert_sent_key("example.com"))


@pytest.mark.asyncio
async def test_force_release_404_when_nothing_to_release():
    request = AsyncMock()
    request.app.state.domain_lock.force_release = AsyncMock(return_value=False)
    request.app.state.redis = AsyncMock()
    request.app.state.redis.delete = AsyncMock(return_value=0)

    with pytest.raises(Exception) as exc_info:
        await status_router.force_release_lock("missing.com", request)
    assert exc_info.value.status_code == 404
