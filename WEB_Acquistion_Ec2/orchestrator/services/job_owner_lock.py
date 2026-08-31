"""Exclusive job locks per domain + OEM username (crawl / discover).

Separate Redis keys from scrape session owner locks — sessions are unchanged.
"""
from __future__ import annotations

import hashlib
from typing import Any, Literal
from urllib.parse import urlparse

from shared.domain_block import (
    apex_domains_from_allowlist,
    session_family_domain,
)
from shared.exceptions import JobOwnerActiveError

JobKind = Literal["crawl", "discover"]


class JobOwnerLock:
    """One active crawl or discover job per (family domain, username)."""

    PREFIX = {
        "crawl": "crawl:owner:",
        "discover": "discover:owner:",
    }
    JOB_INDEX_PREFIX = {
        "crawl": "crawl:owner:job:",
        "discover": "discover:owner:job:",
    }

    def __init__(
        self,
        redis_client,
        ttl_seconds: int = 5400,
        *,
        allowed_domains: list[str] | None = None,
        apex_domains: list[str] | None = None,
    ):
        self._redis = redis_client
        self._ttl = ttl_seconds
        allowlist_apex = apex_domains_from_allowlist(allowed_domains)
        extra = {d.lower() for d in (apex_domains or []) if d}
        self._apex_domains: frozenset[str] = frozenset(allowlist_apex | extra)

    def normalize_owner(self, url: str, username: str) -> tuple[str, str]:
        domain = session_family_domain(
            urlparse(url).netloc or "",
            apex_domains=self._apex_domains,
        )
        user = (username or "").strip()
        return domain, user

    def _owner_key(self, kind: JobKind, domain: str, username: str) -> str:
        digest = hashlib.sha256(f"{domain}\0{username}".encode()).hexdigest()
        return f"{self.PREFIX[kind]}{digest}"

    def _job_key(self, kind: JobKind, job_id: str) -> str:
        return f"{self.JOB_INDEX_PREFIX[kind]}{job_id}"

    @staticmethod
    def _decode(raw: Any) -> str | None:
        if raw is None:
            return None
        if isinstance(raw, bytes):
            return raw.decode()
        return str(raw)

    async def claim(
        self,
        kind: JobKind,
        job_id: str,
        *,
        url: str,
        username: str,
    ) -> tuple[str, str]:
        """Claim exclusive lock. Raises JobOwnerActiveError if held by another job."""
        domain, user = self.normalize_owner(url, username)
        if not domain or not user:
            raise ValueError("url with a host and a non-empty username are required")
        key = self._owner_key(kind, domain, user)
        claimed = await self._redis.set(key, job_id, ex=self._ttl, nx=True)
        if not claimed:
            existing = self._decode(await self._redis.get(key))
            if existing and existing != job_id:
                raise JobOwnerActiveError(kind, existing, domain, user)
            await self._redis.set(key, job_id, ex=self._ttl)
        await self._redis.set(
            self._job_key(kind, job_id),
            f"{domain}\0{user}",
            ex=self._ttl,
        )
        return domain, user

    async def release(self, kind: JobKind, job_id: str) -> bool:
        """Release lock if this job_id holds it. Safe no-op otherwise."""
        job_key = self._job_key(kind, job_id)
        meta = self._decode(await self._redis.get(job_key))
        if not meta or "\0" not in meta:
            await self._redis.delete(job_key)
            return False
        domain, user = meta.split("\0", 1)
        key = self._owner_key(kind, domain, user)
        current = self._decode(await self._redis.get(key))
        released = False
        if current == job_id:
            await self._redis.delete(key)
            released = True
        await self._redis.delete(job_key)
        return released

    async def refresh(self, kind: JobKind, job_id: str) -> bool:
        """Extend TTL while the job is still the holder."""
        job_key = self._job_key(kind, job_id)
        meta = self._decode(await self._redis.get(job_key))
        if not meta or "\0" not in meta:
            return False
        domain, user = meta.split("\0", 1)
        key = self._owner_key(kind, domain, user)
        current = self._decode(await self._redis.get(key))
        if current != job_id:
            return False
        await self._redis.expire(key, self._ttl)
        await self._redis.expire(job_key, self._ttl)
        return True
