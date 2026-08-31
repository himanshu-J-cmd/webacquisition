import ipaddress
import hashlib
import fnmatch
import socket
from typing import List, Optional, Tuple
from urllib.parse import urlparse
import redis.asyncio as aioredis

from shared import logging as slog

logger = slog.get_logger(__name__)


class NetworkGuard:
    """SSRF protection and network security hardening at socket level."""

    # RFC 1918 private ranges
    PRIVATE_RANGES = [
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("127.0.0.0/8"),  # Loopback
        ipaddress.ip_network("169.254.0.0/16"),  # Link-local (includes cloud metadata)
        ipaddress.ip_network("::1/128"),  # IPv6 loopback
        ipaddress.ip_network("fe80::/10"),  # IPv6 link-local
        ipaddress.ip_network("fc00::/7"),  # IPv6 unique local
    ]

    def __init__(
        self,
        redis_client: aioredis.Redis,
        hostname_allowlist: Optional[List[str]] = None,
        allowed_schemes: Optional[List[str]] = None,
        allowed_ports: Optional[List[int]] = None,
    ):
        self._redis = redis_client
        self._hostname_allowlist = hostname_allowlist or []
        self._allowed_schemes = set(allowed_schemes or ["http", "https"])
        self._allowed_ports = set(allowed_ports or [80, 443])

    def _is_private_ip(self, ip_str: str) -> bool:
        """Check if IP is in private/reserved ranges."""
        try:
            ip = ipaddress.ip_address(ip_str)
            for private_range in self.PRIVATE_RANGES:
                if ip in private_range:
                    return True
        except ValueError:
            logger.warning(f"Invalid IP address: {ip_str}")
            return False
        return False

    async def _resolve_hostname(self, hostname: str) -> List[str]:
        """Resolve hostname to IP addresses with caching."""
        cache_key = f"dns:{hostname}"
        cached = await self._redis.get(cache_key)

        if cached:
            if isinstance(cached, bytes):
                cached = cached.decode()
            return cached.split(",")

        try:
            ips = []
            for result in socket.getaddrinfo(hostname, None):
                ip = result[4][0]
                ips.append(ip)

            if ips:
                # Cache for 1 hour
                await self._redis.set(cache_key, ",".join(ips), ex=3600)
                return ips

        except socket.gaierror as e:
            logger.warning(f"DNS resolution failed for {hostname}: {e}")

        return []

    async def is_url_allowed(self, url: str) -> Tuple[bool, str]:
        """Check if URL is allowed by network policy (pre-flight check)."""
        try:
            parsed = urlparse(url)
            hostname = parsed.hostname
            scheme = parsed.scheme.lower()

            if not hostname:
                return False, "Invalid hostname in URL"
            if scheme not in self._allowed_schemes:
                return False, f"URL scheme {scheme or '<empty>'} is not allowed"
            if parsed.username or parsed.password:
                return False, "URLs with embedded credentials are not allowed"

            port = parsed.port
            if port is None:
                port = 443 if scheme == "https" else 80
            if port not in self._allowed_ports:
                return False, f"URL port {port} is not allowed"

            # Check hostname allowlist if configured
            if self._hostname_allowlist:
                if not any(fnmatch.fnmatch(hostname, pattern) for pattern in self._hostname_allowlist):
                    return False, f"Hostname {hostname} not in allowlist"

            # Resolve hostname
            ips = await self._resolve_hostname(hostname)
            if not ips:
                return False, f"Failed to resolve hostname {hostname}"

            # Check all resolved IPs
            for ip in ips:
                if self._is_private_ip(ip):
                    return False, f"Hostname {hostname} resolves to private IP {ip}"

            return True, "Allowed"

        except Exception as e:
            logger.error(f"Network guard error for {url}: {e}")
            return False, f"Network guard error: {e}"

    async def assert_url_allowed(self, url: str) -> None:
        """Raise ValueError if a URL is not allowed."""
        allowed, reason = await self.is_url_allowed(url)
        if not allowed:
            raise ValueError(reason)

    async def log_egress_request(
        self,
        job_id: str,
        url: str,
        allowed: bool,
        reason: str,
    ) -> None:
        """Log egress request for security audit."""
        await self._redis.set(
            f"egress_log:{job_id}:{hashlib.md5(url.encode()).hexdigest()}",
            f"{url}|{allowed}|{reason}",
            ex=86400,
        )

    def add_hostname_to_allowlist(self, hostname: str) -> None:
        """Add hostname to allowlist."""
        if hostname not in self._hostname_allowlist:
            self._hostname_allowlist.append(hostname)
            logger.info(f"Added {hostname} to network allowlist")

    def remove_hostname_from_allowlist(self, hostname: str) -> None:
        """Remove hostname from allowlist."""
        if hostname in self._hostname_allowlist:
            self._hostname_allowlist.remove(hostname)
            logger.info(f"Removed {hostname} from network allowlist")

    async def clear_dns_cache(self, hostname: Optional[str] = None) -> None:
        """Clear DNS resolution cache."""
        if hostname:
            await self._redis.delete(f"dns:{hostname}")
            logger.info(f"Cleared DNS cache for {hostname}")
        else:
            keys = await self._redis.keys("dns:*")
            if keys:
                await self._redis.delete(*keys)
            logger.info("Cleared all DNS cache")
