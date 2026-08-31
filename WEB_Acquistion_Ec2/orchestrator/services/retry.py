from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import httpx


def http_retry(max_attempts: int = 2):
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        reraise=True,
    )


class TokenRefreshService:
    """Manages site authentication tokens with one-retry refresh on 401/403."""

    def __init__(self, redis_client, secrets_loader):
        self._redis = redis_client
        self._secrets = secrets_loader
        self._auth_failures: dict[str, int] = {}

    async def get_token(self, site: str) -> str | None:
        val = await self._redis.get(f"authtoken:{site}")
        return val.decode() if isinstance(val, bytes) else val

    async def store_token(self, site: str, token: str, ttl: int = 3600) -> None:
        await self._redis.set(f"authtoken:{site}", token, ex=ttl)

    async def handle_auth_failure(self, site: str) -> bool:
        """Returns True if a refresh should be attempted, False if already failed twice."""
        failures = self._auth_failures.get(site, 0)
        if failures >= 1:
            self._auth_failures[site] = 0
            return False
        self._auth_failures[site] = failures + 1
        return True

    def reset_failures(self, site: str) -> None:
        self._auth_failures.pop(site, None)
