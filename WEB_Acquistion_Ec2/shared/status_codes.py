from enum import IntEnum


class PlatformStatus(IntEnum):
    UNAUTHORIZED = 401
    DOMAIN_LOCK_CONFLICT = 409
    PLATFORM_THROTTLE = 430
    TARGET_BLOCKED = 531
    FIRECRAWL_UNAVAILABLE = 503


MESSAGES = {
    PlatformStatus.UNAUTHORIZED: "Missing or invalid API key",
    PlatformStatus.DOMAIN_LOCK_CONFLICT: "Domain is locked by another active job",
    PlatformStatus.PLATFORM_THROTTLE: "Request rejected: quota or per-domain rate limit exceeded",
    PlatformStatus.TARGET_BLOCKED: "Target site unavailable or blocking requests",
    PlatformStatus.FIRECRAWL_UNAVAILABLE: "Extraction service temporarily unavailable",
}
