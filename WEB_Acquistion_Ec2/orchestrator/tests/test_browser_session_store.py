import pytest

from orchestrator.services.browser_session_store import BrowserSessionStore
from orchestrator.services.in_memory_store import InMemoryRedisClient
from shared.acquisition_session import AcquisitionSessionConfig


@pytest.mark.asyncio
async def test_browser_session_store_create_touch_delete():
    store = BrowserSessionStore(InMemoryRedisClient(), ttl_seconds=60)
    await store.create("sid-1", browser_mode="undetected", enable_stealth=True, headless=False)
    assert await store.exists("sid-1")
    rec = await store.get("sid-1")
    assert rec is not None
    assert rec.status == "allocated"
    assert rec.browser_mode == "undetected"
    await store.touch("sid-1", url="https://example.com", active=True)
    rec = await store.get("sid-1")
    assert rec.status == "active"
    assert rec.last_url == "https://example.com"
    assert await store.delete("sid-1")
    assert not await store.exists("sid-1")


@pytest.mark.asyncio
async def test_browser_session_store_record_active():
    store = BrowserSessionStore(InMemoryRedisClient(), ttl_seconds=60)
    await store.create("sid-2")
    await store.record_active("sid-2", 120.0)
    await store.record_active("sid-2", 30.0)
    rec = await store.get("sid-2")
    assert rec is not None
    assert rec.active_seconds == 150.0


@pytest.mark.asyncio
async def test_browser_session_store_enforce_break_resets_active():
    store = BrowserSessionStore(InMemoryRedisClient(), ttl_seconds=60)
    await store.create("sid-3")
    rec = await store.get("sid-3")
    assert rec is not None
    rec.active_seconds = 3600.0
    await store._redis.set(store._key("sid-3"), rec.model_dump_json(), ex=60)

    config = AcquisitionSessionConfig(max_seconds=3600, pause_min_seconds=0, pause_max_seconds=0)
    await store.enforce_break_if_due("sid-3", config)

    rec = await store.get("sid-3")
    assert rec is not None
    assert rec.active_seconds == 0.0
    assert rec.acquisition_sessions_completed == 1


@pytest.mark.asyncio
async def test_browser_session_store_enforce_break_returns_429():
    from shared.exceptions import AcquisitionPausedError

    store = BrowserSessionStore(InMemoryRedisClient(), ttl_seconds=60)
    await store.create("sid-4")
    rec = await store.get("sid-4")
    assert rec is not None
    rec.active_seconds = 3600.0
    await store._redis.set(store._key("sid-4"), rec.model_dump_json(), ex=60)

    config = AcquisitionSessionConfig(max_seconds=3600, pause_min_seconds=5, pause_max_seconds=5)
    with pytest.raises(AcquisitionPausedError) as exc_info:
        await store.enforce_break_if_due("sid-4", config)
    assert exc_info.value.retry_after_seconds == 5.0

    rec = await store.get("sid-4")
    assert rec is not None
    assert rec.last_paused_at is not None
    assert rec.last_pause_duration_seconds == 5.0


@pytest.mark.asyncio
async def test_browser_session_store_purge_all():
    store = BrowserSessionStore(InMemoryRedisClient(persist=False), ttl_seconds=60)
    await store.create("sid-a")
    await store.create("sid-b")
    purged = await store.purge_all()
    assert set(purged) == {"sid-a", "sid-b"}
    assert not await store.exists("sid-a")
    assert not await store.exists("sid-b")


@pytest.mark.asyncio
async def test_browser_session_owner_lock_one_per_domain_username():
    from shared.exceptions import SessionAlreadyActiveError

    store = BrowserSessionStore(InMemoryRedisClient(persist=False), ttl_seconds=60)
    url = "https://kiatechinfo.snapon.com/login"
    await store.claim_owner("sid-1", url=url, username="content26")
    rec = await store.create("sid-1", url=url, username="content26")
    assert rec.domain == "kiatechinfo.snapon.com"
    assert rec.username == "content26"

    with pytest.raises(SessionAlreadyActiveError) as exc:
        await store.claim_owner("sid-2", url="https://kiatechinfo.snapon.com/other", username="content26")
    assert exc.value.session_id == "sid-1"

    await store.claim_owner("sid-3", url=url, username="other-user")
    await store.delete("sid-1")
    await store.claim_owner("sid-4", url=url, username="content26")


@pytest.mark.asyncio
async def test_browser_session_owner_lock_groups_mazda_subdomains():
    from shared.exceptions import SessionAlreadyActiveError

    store = BrowserSessionStore(
        InMemoryRedisClient(persist=False),
        ttl_seconds=60,
        allowed_domains=["mazdaserviceinfo.com", "*.mazdaserviceinfo.com"],
    )
    await store.claim_owner(
        "sid-www", url="https://www.mazdaserviceinfo.com/login", username="mazda-user"
    )
    rec = await store.create(
        "sid-www", url="https://www.mazdaserviceinfo.com/login", username="mazda-user"
    )
    assert rec.domain == "mazdaserviceinfo.com"

    with pytest.raises(SessionAlreadyActiveError) as exc:
        await store.claim_owner(
            "sid-am",
            url="https://am.mazdaserviceinfo.com/mazdagms3/index",
            username="mazda-user",
        )
    assert exc.value.session_id == "sid-www"
    assert exc.value.domain == "mazdaserviceinfo.com"


@pytest.mark.asyncio
async def test_browser_session_owner_lock_stale_takeover():
    store = BrowserSessionStore(InMemoryRedisClient(persist=False), ttl_seconds=60)
    url = "https://example.com/"
    await store.claim_owner("gone", url=url, username="alice")
    # Session record never written / already deleted — lock is stale.
    await store.claim_owner("fresh", url=url, username="alice")
    rec = await store.create("fresh", url=url, username="alice")
    assert rec.session_id == "fresh"
