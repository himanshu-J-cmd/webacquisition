import httpx
from orchestrator.services.egress_proxy import is_proxy_connection_error
from orchestrator.services.browser_lifecycle import (
    is_browser_closed_error,
    is_page_navigating_error,
)
from shared.exceptions import (
    TargetBlockedError,
    FirecrawlUnavailableError,
    EgressProxyUnavailableError,
    RateLimitError,
    PlatformError,
)
from shared.domain_block import parse_blocked_reason


def map_upstream_error(exc: Exception, domain: str = "") -> PlatformError:
    if isinstance(exc, PlatformError):
        return exc

    if isinstance(exc, httpx.TimeoutException):
        return TargetBlockedError(f"Request to {domain} timed out")

    if isinstance(exc, httpx.ConnectError):
        return FirecrawlUnavailableError(str(exc))

    message = str(exc)
    if is_proxy_connection_error(message):
        return EgressProxyUnavailableError(upstream_detail=message)

    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 531:
            reason = (
                parse_blocked_reason(exc.response.content)
                or f"Target blocked for {domain}"
            )
            return TargetBlockedError(reason, domain=domain, block_reason=reason)
        if status == 429:
            return TargetBlockedError(f"429 from {domain}")
        if status in (401, 403):
            from shared.exceptions import AuthRefreshError
            return AuthRefreshError(domain)
        if status >= 500:
            return FirecrawlUnavailableError(f"upstream {status}")

    if is_browser_closed_error(exc):
        return FirecrawlUnavailableError(str(exc), session_lost=True)

    if is_page_navigating_error(exc):
        return FirecrawlUnavailableError(
            f"Page still navigating after actions; retry the scrape: {exc}"
        )

    return TargetBlockedError(str(exc))
