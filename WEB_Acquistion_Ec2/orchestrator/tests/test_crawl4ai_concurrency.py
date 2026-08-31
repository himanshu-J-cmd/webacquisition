import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import Request

from orchestrator.crawl4ai_client import Crawl4AIClient
from orchestrator.config import OrchestratorSettings
from orchestrator.routers.scrape import SessionCreateRequest, create_session
from shared.exceptions import BrowserPoolFullError


@pytest.fixture
def client():
    settings = OrchestratorSettings(
        crawl4ai_isolated_sessions=True,
        crawl4ai_max_browser_sessions=2,
        crawl4ai_max_concurrent_scrapes=2,
    )
    return Crawl4AIClient(settings=settings)


@pytest.mark.asyncio
async def test_reserve_browser_session_enforces_pool_limit(client):
    await client.reserve_browser_session("s1", browser_mode="undetected")
    await client.reserve_browser_session("s2", browser_mode="undetected")
    with pytest.raises(BrowserPoolFullError) as exc:
        await client.reserve_browser_session("s3", browser_mode="undetected")
    assert exc.value.limit == 2


@pytest.mark.asyncio
async def test_release_browser_session_frees_slot(client):
    await client.reserve_browser_session("s1", browser_mode="undetected")
    await client.reserve_browser_session("s2", browser_mode="undetected")
    await client.release_browser_session("s1")
    await client.reserve_browser_session("s3", browser_mode="undetected")
    assert "s3" in client._session_slots


def test_action_pacing_clock_is_per_session_and_family(client):
    url_a = "https://kiatechinfo.snapon.com/x"
    url_other = "https://nissan.oempartsonline.com/z"
    client._store_action_last_start("sess-1", url_a, 10.0)
    assert client._take_action_last_start("sess-1", url_a) == 10.0
    assert client._take_action_last_start("sess-2", url_a) is None
    assert client._take_action_last_start("sess-1", url_other) is None
    assert client._take_action_last_start(None, url_a) is None
    client._clear_action_last_start("sess-1")
    assert client._take_action_last_start("sess-1", url_a) is None


@pytest.mark.asyncio
async def test_purge_browser_sessions_clears_pool(client):
    await client.reserve_browser_session("s1", browser_mode="undetected")
    await client.reserve_browser_session("s2", browser_mode="undetected")
    released = await client.purge_browser_sessions()
    assert set(released) == {"s1", "s2"}
    assert client.browser_pool_status()["active"] == 0

@pytest.mark.asyncio
async def test_concurrent_scrape_semaphore_limits_parallelism(client):
    active = 0
    peak = 0
    lock = asyncio.Lock()

    async def work():
        nonlocal active, peak
        async with lock:
            active += 1
            peak = max(peak, active)
        await asyncio.sleep(0.05)
        async with lock:
            active -= 1

    async def run():
        return await client._run_with_concurrency_limit(work)

    await asyncio.gather(*(run() for _ in range(4)))
    assert peak <= 2


def test_uses_isolated_session_when_session_id_present(client):
    from shared.types import ScrapeRequest

    assert client._uses_isolated_session(
        ScrapeRequest(url="https://example.com", session_id="abc")
    )
    assert not client._uses_isolated_session(
        ScrapeRequest(url="https://example.com")
    )


@pytest.mark.asyncio
async def test_create_session_lazy_spawn(monkeypatch):
    """POST /scrape/sessions reserves slot only; Chrome starts on first scrape."""
    session_id = str(uuid.uuid4())
    monkeypatch.setattr(
        "orchestrator.routers.scrape.uuid.uuid4",
        lambda: uuid.UUID(session_id),
    )

    crawl4ai = MagicMock()
    crawl4ai.reserve_browser_session = AsyncMock()
    crawl4ai.spawn_isolated_browser = AsyncMock()
    crawl4ai.release_browser_session = AsyncMock()

    browser_session_store = MagicMock()
    browser_session_store.normalize_owner = lambda url, username: (
        "example.com",
        username.strip(),
    )
    browser_session_store.claim_owner = AsyncMock()
    browser_session_store.release_owner = AsyncMock()
    browser_session_store.create = AsyncMock()
    browser_session_store.delete = AsyncMock()

    request = MagicMock(spec=Request)
    request.app.state.crawl4ai = crawl4ai
    request.app.state.browser_session_store = browser_session_store
    request.app.state.settings = OrchestratorSettings(
        environment="test",
        acquisition_window_enabled=False,
    )

    body = SessionCreateRequest(
        url="https://example.com/",
        username="alice",
        browser_mode="undetected",
        enable_stealth=True,
        headless=True,
    )

    result = await create_session(body, request, current_user=("user", None))

    assert result == {"session_id": session_id, "domain": "example.com", "username": "alice"}
    crawl4ai.spawn_isolated_browser.assert_not_called()
    browser_session_store.claim_owner.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_session_rejects_duplicate_owner():
    from shared.exceptions import SessionAlreadyActiveError

    crawl4ai = MagicMock()
    crawl4ai.reserve_browser_session = AsyncMock()
    browser_session_store = MagicMock()
    browser_session_store.normalize_owner = lambda url, username: ("kiatechinfo.snapon.com", username)
    browser_session_store.claim_owner = AsyncMock(
        side_effect=SessionAlreadyActiveError(
            "existing-sid", "kiatechinfo.snapon.com", "content26"
        )
    )
    request = MagicMock(spec=Request)
    request.app.state.crawl4ai = crawl4ai
    request.app.state.browser_session_store = browser_session_store
    request.app.state.settings = OrchestratorSettings(
        environment="test",
        acquisition_window_enabled=False,
    )
    body = SessionCreateRequest(
        url="https://kiatechinfo.snapon.com/",
        username="content26",
    )
    with pytest.raises(SessionAlreadyActiveError) as exc:
        await create_session(body, request, current_user=("user", None))
    assert exc.value.session_id == "existing-sid"
    crawl4ai.reserve_browser_session.assert_not_called()