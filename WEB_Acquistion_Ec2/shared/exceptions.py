class PlatformError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class UnauthorizedError(PlatformError):
    def __init__(self, detail: str = "Missing or invalid API key"):
        super().__init__(401, detail)


class DomainLockError(PlatformError):
    def __init__(self, holder_job_id: str, domain: str):
        self.holder_job_id = holder_job_id
        super().__init__(409, f"Domain '{domain}' locked by job {holder_job_id}")


class QuotaExceededError(PlatformError):
    def __init__(self, limit: int, used: int):
        self.limit = limit
        self.used = used
        super().__init__(430, f"Quota exceeded: {used}/{limit} requests used")


class RateLimitError(PlatformError):
    def __init__(self, domain: str):
        super().__init__(430, f"Per-domain rate limit exceeded for {domain}")


class AcquisitionPausedError(PlatformError):
    """Mandatory acquisition rest; client should wait retry_after_seconds then retry."""

    def __init__(
        self,
        retry_after_seconds: float,
        *,
        session_id: str = "",
        acquisition_sessions_completed: int = 0,
    ):
        self.retry_after_seconds = max(0.0, float(retry_after_seconds))
        self.session_id = session_id
        self.acquisition_paused = True
        self.acquisition_sessions_completed = acquisition_sessions_completed
        secs = int(self.retry_after_seconds + 0.999)
        super().__init__(
            429,
            f"Acquisition session break required; retry after {secs}s",
        )


class TargetBlockedError(PlatformError):
    def __init__(
        self,
        detail: str = "Target site unavailable or blocking",
        *,
        domain: str = "",
        block_reason: str = "",
    ):
        self.domain = domain
        self.block_reason = block_reason or detail
        super().__init__(531, detail)


class FirecrawlUnavailableError(PlatformError):
    def __init__(self, upstream_detail: str = "", *, session_lost: bool = False):
        self.upstream_detail = upstream_detail
        self.session_lost = session_lost
        detail = upstream_detail or "Extraction service temporarily unavailable"
        if session_lost:
            detail += (
                "; browser session was lost — create a new session_id and restart the flow"
            )
        super().__init__(503, detail)


class BrowserPoolFullError(PlatformError):
    def __init__(self, limit: int):
        self.limit = limit
        super().__init__(
            503,
            f"Browser session pool full ({limit} concurrent OEM sessions). Retry later.",
        )


class EgressProxyUnavailableError(FirecrawlUnavailableError):
    """Raised when egress-proxy is unreachable after retry/recovery attempts."""

    def __init__(
        self,
        upstream_detail: str = "",
        proxy_url: str = "",
        *,
        session_lost: bool = False,
    ):
        self.proxy_url = proxy_url
        self.session_lost = session_lost
        detail = upstream_detail or "Egress proxy unreachable"
        if session_lost:
            detail += (
                "; browser session was reset — create a new session_id and restart the flow"
            )
        super().__init__(detail)


class CacheMissError(PlatformError):
    def __init__(self, key: str):
        super().__init__(404, f"Cache miss in cache_only mode for key: {key}")


class SessionExpiredError(PlatformError):
    def __init__(self, session_id: str):
        super().__init__(410, f"Browser session '{session_id}' has expired")


class SessionAlreadyActiveError(PlatformError):
    """Only one live scrape session is allowed per target domain + OEM username."""

    def __init__(self, session_id: str, domain: str, username: str):
        self.session_id = session_id
        self.domain = domain
        self.username = username
        super().__init__(
            409,
            (
                f"A scrape session already exists for domain '{domain}' "
                f"and username '{username}' (session_id={session_id}). "
                "Delete that session before creating a new one."
            ),
        )


class JobOwnerActiveError(PlatformError):
    """Only one active crawl/discover job is allowed per domain + OEM username."""

    def __init__(self, kind: str, job_id: str, domain: str, username: str):
        self.kind = kind
        self.holder_job_id = job_id
        self.job_id = job_id
        self.domain = domain
        self.username = username
        label = "crawl" if kind == "crawl" else "discovery"
        super().__init__(
            409,
            (
                f"A {label} job already exists for domain '{domain}' "
                f"and username '{username}' (job_id={job_id}). "
                f"Cancel or wait for that job before starting a new {label}."
            ),
        )


class AcquisitionWindowClosedError(PlatformError):
    """Scheduled off-hours purge — client must stop the job, not recreate a session."""

    def __init__(self, window_resume_at: str = ""):
        self.acquisition_window_closed = True
        self.window_resume_at = window_resume_at
        detail = "Acquisition window closed; browser session terminated at scheduled purge"
        if window_resume_at:
            detail += f"; window re-opens at {window_resume_at}"
        super().__init__(410, detail)


class AuthRefreshError(PlatformError):
    def __init__(self, site: str):
        super().__init__(502, f"Authentication refresh failed for site: {site}")
