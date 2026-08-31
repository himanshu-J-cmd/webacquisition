from shared.exceptions import (
    AcquisitionPausedError,
    AcquisitionWindowClosedError,
    AuthRefreshError,
    BrowserPoolFullError,
    CacheMissError,
    DomainLockError,
    EgressProxyUnavailableError,
    FirecrawlUnavailableError,
    JobOwnerActiveError,
    QuotaExceededError,
    RateLimitError,
    SessionAlreadyActiveError,
    SessionExpiredError,
    TargetBlockedError,
    UnauthorizedError,
)


def test_exception_constructors():
    assert UnauthorizedError().status_code == 401
    err = DomainLockError("job-1", "example.com")
    assert err.status_code == 409
    assert err.holder_job_id == "job-1"
    quota = QuotaExceededError(10, 11)
    assert quota.limit == 10 and quota.used == 11
    assert RateLimitError("oem.example").status_code == 430
    paused = AcquisitionPausedError(2.2, session_id="s1", acquisition_sessions_completed=3)
    assert paused.retry_after_seconds == 2.2
    blocked = TargetBlockedError("nope", domain="oem.example", block_reason="cf")
    assert blocked.domain == "oem.example"
    fc = FirecrawlUnavailableError("down", session_lost=True)
    assert fc.session_lost and "session" in fc.detail
    assert BrowserPoolFullError(25).status_code == 503
    proxy = EgressProxyUnavailableError("boom", proxy_url="http://p", session_lost=True)
    assert proxy.proxy_url == "http://p"
    assert CacheMissError("k").status_code == 404
    assert SessionExpiredError("abc").status_code == 410
    active = SessionAlreadyActiveError("sid", "d.com", "user")
    assert active.username == "user"
    owner = JobOwnerActiveError("crawl", "j1", "d.com", "user")
    assert "crawl" in owner.detail
    window = AcquisitionWindowClosedError("2026-01-01T09:00:00+05:30")
    assert window.window_resume_at
    assert AcquisitionWindowClosedError().status_code == 410
    assert AuthRefreshError("kia").status_code == 502
