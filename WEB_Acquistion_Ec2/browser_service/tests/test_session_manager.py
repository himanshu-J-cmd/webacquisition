import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock
from browser_service.services.session_manager import SessionManager
from shared.domain_block import ACQ_SESSION_HEADER
from shared.exceptions import SessionExpiredError


def make_manager(**kwargs):
    return SessionManager(
        max_sessions=kwargs.get("max_sessions", 3),
        max_duration_s=kwargs.get("max_duration_s", 600),
        inactivity_timeout_s=kwargs.get("inactivity_timeout_s", 300),
    )


@pytest.mark.asyncio
async def test_session_expired_raises():
    mgr = make_manager()
    with pytest.raises(SessionExpiredError):
        await mgr.get_page("nonexistent-session-id")


@pytest.mark.asyncio
async def test_inactivity_expiry():
    mgr = make_manager(inactivity_timeout_s=10)
    session_id = "test-session"
    mock_context = AsyncMock()
    mgr._sessions[session_id] = {
        "context": mock_context,
        "page": AsyncMock(),
        "created_at": datetime.now(timezone.utc) - timedelta(seconds=5),
        "last_active": datetime.now(timezone.utc) - timedelta(seconds=15),
        "in_use": 0,
    }
    with pytest.raises(SessionExpiredError):
        mgr._check_alive(session_id)


@pytest.mark.asyncio
async def test_in_use_session_not_evicted():
    mgr = make_manager(max_sessions=1)
    session_id = "busy-session"
    mgr._sessions[session_id] = {
        "context": AsyncMock(),
        "page": AsyncMock(),
        "created_at": datetime.now(timezone.utc) - timedelta(hours=1),
        "last_active": datetime.now(timezone.utc) - timedelta(hours=1),
        "in_use": 1,
    }
    await mgr._evict_expired()
    assert session_id in mgr._sessions


@pytest.mark.asyncio
async def test_context_tagged_with_session_header():
    """Egress proxy can only name a blocked session if the context carries the tag."""
    mgr = make_manager()
    mgr._browser = AsyncMock()
    await mgr._new_context(
        headless=True, browser_mode="default", enable_stealth=False, session_id="sess-1"
    )
    kwargs = mgr._browser.new_context.call_args.kwargs
    assert kwargs["extra_http_headers"][ACQ_SESSION_HEADER] == "sess-1"


@pytest.mark.asyncio
async def test_session_header_survives_stealth_headers():
    """Stealth mode sets its own headers — the session tag must not be overwritten."""
    mgr = make_manager()
    mgr._browser = AsyncMock()
    await mgr._new_context(
        headless=True, browser_mode="stealth", enable_stealth=True, session_id="sess-2"
    )
    headers = mgr._browser.new_context.call_args.kwargs["extra_http_headers"]
    assert headers[ACQ_SESSION_HEADER] == "sess-2"
    assert headers["Sec-Fetch-Mode"] == "navigate"


@pytest.mark.asyncio
async def test_no_session_header_without_id():
    mgr = make_manager()
    mgr._browser = AsyncMock()
    await mgr._new_context(
        headless=True, browser_mode="default", enable_stealth=False, session_id=None
    )
    kwargs = mgr._browser.new_context.call_args.kwargs
    assert ACQ_SESSION_HEADER not in kwargs.get("extra_http_headers", {})


@pytest.mark.asyncio
async def test_render_tags_callers_acquisition_session(monkeypatch):
    """An alert must name the orchestrator's scrape, not this service's internal uuid."""
    mgr = make_manager()
    mgr._browser = AsyncMock()
    captured = {}

    async def fake_new_context(**kwargs):
        captured.update(kwargs)
        return AsyncMock()

    monkeypatch.setattr(mgr, "_new_context", fake_new_context)
    internal_id = await mgr.create_session(acq_session_id="orchestrator-session-9")
    assert captured["session_id"] == "orchestrator-session-9"
    assert internal_id != "orchestrator-session-9"
