import re
import fnmatch
import httpx
from urllib.parse import urlparse, urljoin
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, List, Tuple
import redis.asyncio as aioredis
from dataclasses import dataclass

from shared import logging as slog

logger = slog.get_logger(__name__)


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    allowed_by: str  # "allowlist", "robots.txt", "domain_policy"
    legal_classification: Optional[str] = None


class PolicyEngine:
    """URL policy & compliance engine with domain allowlist and robots.txt enforcement."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        allowed_domains: List[str],
        network_guard=None,
        robots_cache_ttl_hours: int = 1,
    ):
        self._redis = redis_client
        self._allowed_domains = allowed_domains  # Can be globs: "*.example.com", regexes prefixed with "^"
        self._network_guard = network_guard
        self._robots_cache_ttl = robots_cache_ttl_hours * 3600
        self._ua = "Crawl4AI/0.8.6"  # User-Agent for robots.txt

    def _domain_matches(self, domain: str) -> bool:
        """Check if domain matches any allowed pattern."""
        for pattern in self._allowed_domains:
            if pattern.startswith("^"):
                # Regex pattern
                if re.match(pattern, domain):
                    return True
            else:
                # Glob pattern
                if fnmatch.fnmatch(domain, pattern):
                    return True
        return False

    async def _fetch_robots_txt(self, domain: str) -> Optional[str]:
        """Fetch and cache robots.txt for a domain."""
        cache_key = f"robots:{domain}"
        cached = await self._redis.get(cache_key)
        if cached:
            if isinstance(cached, bytes):
                cached = cached.decode()
            return cached

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                url = f"https://{domain}/robots.txt"
                if self._network_guard:
                    await self._network_guard.assert_url_allowed(url)
                response = await client.get(url, follow_redirects=False)

                if response.status_code == 200:
                    content = response.text
                    await self._redis.set(cache_key, content, ex=self._robots_cache_ttl)
                    logger.info(f"Fetched robots.txt for {domain}")
                    return content
                if response.is_redirect:
                    logger.warning(f"robots.txt redirect ignored for {domain}: {response.headers.get('location')}")
        except Exception as e:
            logger.warning(f"Failed to fetch robots.txt for {domain}: {e}")

        return None

    def _parse_robots_txt(
        self, robots_content: str, user_agent: Optional[str] = None
    ) -> Tuple[List[str], Optional[int]]:
        """Parse robots.txt and return disallowed paths and crawl-delay."""
        if not user_agent:
            user_agent = self._ua

        disallowed = []
        crawl_delay = None
        applicable_section = False
        wildcard_section = False

        for line in robots_content.split("\n"):
            line = line.split("#")[0].strip()
            if not line:
                continue

            if line.lower().startswith("user-agent:"):
                ua = line.split(":", 1)[1].strip()
                applicable_section = ua == "*" or ua.lower() in user_agent.lower()
                wildcard_section = ua == "*"
                continue

            if not applicable_section and not wildcard_section:
                continue

            if line.lower().startswith("disallow:"):
                path = line.split(":", 1)[1].strip()
                if path:
                    disallowed.append(path)

            if line.lower().startswith("crawl-delay:"):
                try:
                    crawl_delay = int(float(line.split(":", 1)[1].strip()))
                except ValueError:
                    pass

        return disallowed, crawl_delay

    def _path_matches_disallow(self, path: str, disallowed_patterns: List[str]) -> bool:
        """Check if path matches any disallowed pattern."""
        for pattern in disallowed_patterns:
            if pattern == "/":
                return True
            if path.startswith(pattern):
                return True
            # Handle wildcard patterns
            if "*" in pattern:
                if fnmatch.fnmatch(path, pattern):
                    return True

        return False

    async def check_url_policy(self, url: str) -> PolicyDecision:
        """Check if URL is allowed by policy."""
        try:
            parsed = urlparse(url)
            domain = parsed.netloc
            path = parsed.path or "/"

            # Check domain allowlist
            if not self._domain_matches(domain):
                return PolicyDecision(
                    allowed=False,
                    reason=f"Domain {domain} not in allowlist",
                    allowed_by="allowlist",
                )

            # Fetch and check robots.txt
            robots_content = await self._fetch_robots_txt(domain)
            if robots_content:
                disallowed, crawl_delay = self._parse_robots_txt(robots_content)

                if self._path_matches_disallow(path, disallowed):
                    return PolicyDecision(
                        allowed=False,
                        reason=f"Path {path} disallowed by robots.txt",
                        allowed_by="robots.txt",
                    )

            return PolicyDecision(
                allowed=True,
                reason="Allowed by domain policy",
                allowed_by="allowlist",
            )

        except Exception as e:
            logger.error(f"Policy check error for {url}: {e}")
            return PolicyDecision(
                allowed=False,
                reason=f"Policy check error: {e}",
                allowed_by="error",
            )

    async def set_domain_legal_classification(
        self, domain: str, classification: str
    ) -> None:
        """Tag a domain with legal classification."""
        # Classifications: "public-data", "personal-data-risk", "restricted"
        await self._redis.set(
            f"domain:legal:{domain}",
            classification,
            ex=None,
        )

    async def get_domain_legal_classification(
        self, domain: str
    ) -> Optional[str]:
        """Get legal classification for a domain."""
        classification = await self._redis.get(f"domain:legal:{domain}")
        if classification:
            if isinstance(classification, bytes):
                classification = classification.decode()
        return classification

    async def reload_allowlist(self, new_domains: List[str]) -> None:
        """Hot-reload domain allowlist without restart."""
        self._allowed_domains = new_domains
        logger.info(f"Reloaded allowlist with {len(new_domains)} domains")

    async def clear_robots_cache(self, domain: Optional[str] = None) -> None:
        """Clear robots.txt cache for a domain or all domains."""
        if domain:
            await self._redis.delete(f"robots:{domain}")
            logger.info(f"Cleared robots.txt cache for {domain}")
        else:
            keys = await self._redis.keys("robots:*")
            if keys:
                await self._redis.delete(*keys)
            logger.info("Cleared all robots.txt cache")
