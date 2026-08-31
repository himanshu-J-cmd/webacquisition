"""Redis-backed registry for scrape session_id (survives orchestrator restarts)."""

import hashlib
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel

from shared.acquisition_session import (
    AcquisitionSessionConfig,
    AcquisitionSessionTracker,
    acquisition_config_from_values,
)
from shared.domain_block import (
    apex_domains_from_allowlist,
    session_family_domain,
)
from shared.exceptions import AcquisitionPausedError, SessionAlreadyActiveError


class BrowserSessionRecord(BaseModel):
    session_id: str
    status: str  # allocated | active | closed
    browser_mode: str = "default"
    enable_stealth: bool = False
    headless: bool | None = None
    authenticated: bool = False
    created_at: str
    updated_at: str
    last_url: str | None = None
    url: str | None = None
    username: str | None = None
    domain: str | None = None
    active_seconds: float = 0.0
    acquisition_sessions_completed: int = 0
    last_paused_at: str | None = None
    last_pause_duration_seconds: float | None = None


class BrowserSessionStore:
    PREFIX = "scrape:session:"
    OWNER_PREFIX = "scrape:owner:"

    def __init__(
        self,
        redis_client,
        ttl_seconds: int = 7200,
        *,
        allowed_domains: list[str] | None = None,
        apex_domains: list[str] | None = None,
    ):
        self._redis = redis_client
        self._ttl = ttl_seconds
        allowlist_apex = apex_domains_from_allowlist(allowed_domains)
        extra = {d.lower() for d in (apex_domains or []) if d}
        self._apex_domains: frozenset[str] = frozenset(allowlist_apex | extra)

    def _key(self, session_id: str) -> str:
        return f"{self.PREFIX}{session_id}"

    def normalize_owner(self, url: str, username: str) -> tuple[str, str]:
        """Owner key is the OEM family apex when known (www + am Mazda share one lock)."""
        domain = session_family_domain(
            urlparse(url).netloc or "",
            apex_domains=self._apex_domains,
        )
        user = (username or "").strip()
        return domain, user

    def _owner_key(self, domain: str, username: str) -> str:
        digest = hashlib.sha256(f"{domain}\0{username}".encode()).hexdigest()
        return f"{self.OWNER_PREFIX}{digest}"

    @staticmethod
    def _decode(raw: Any) -> str | None:
        if raw is None:
            return None
        if isinstance(raw, bytes):
            return raw.decode()
        return str(raw)

    async def claim_owner(self, session_id: str, *, url: str, username: str) -> None:
        """Exclusive lock: one live session per domain + username until delete."""
        domain, user = self.normalize_owner(url, username)
        if not domain or not user:
            raise ValueError("url with a host and a non-empty username are required")
        key = self._owner_key(domain, user)
        claimed = await self._redis.set(key, session_id, ex=self._ttl, nx=True)
        if claimed:
            return
        existing = self._decode(await self._redis.get(key))
        if existing:
            record = await self.get(existing)
            if record:
                raise SessionAlreadyActiveError(existing, domain, user)
        await self._redis.set(key, session_id, ex=self._ttl)

    async def release_owner(
        self,
        session_id: str,
        *,
        record: BrowserSessionRecord | None = None,
        url: str | None = None,
        username: str | None = None,
    ) -> None:
        rec = record or await self.get(session_id)
        domain = rec.domain if rec else None
        user = rec.username if rec else None
        if (not domain or not user) and url and username:
            domain, user = self.normalize_owner(url, username)
        if not domain or not user:
            return
        key = self._owner_key(domain, user)
        current = self._decode(await self._redis.get(key))
        if current == session_id:
            await self._redis.delete(key)

    async def _refresh_owner_ttl(self, record: BrowserSessionRecord) -> None:
        if not record.domain or not record.username:
            return
        await self._redis.expire(self._owner_key(record.domain, record.username), self._ttl)

    async def create(
        self,
        session_id: str,
        *,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        headless: bool | None = None,
        url: str | None = None,
        username: str | None = None,
    ) -> BrowserSessionRecord:
        now = datetime.now(timezone.utc).isoformat()
        domain, user = self.normalize_owner(url or "", username or "") if url or username else ("", "")
        record = BrowserSessionRecord(
            session_id=session_id,
            status="allocated",
            browser_mode=browser_mode,
            enable_stealth=enable_stealth,
            headless=headless,
            created_at=now,
            updated_at=now,
            url=url,
            username=user or None,
            domain=domain or None,
        )
        await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
        return record

    async def get(self, session_id: str) -> BrowserSessionRecord | None:
        data = await self._redis.get(self._key(session_id))
        if not data:
            return None
        raw = data.decode() if isinstance(data, bytes) else data
        return BrowserSessionRecord.model_validate_json(raw)

    async def exists(self, session_id: str) -> bool:
        return bool(await self._redis.exists(self._key(session_id)))

    async def touch(self, session_id: str, *, url: str | None = None, active: bool = False) -> None:
        record = await self.get(session_id)
        if not record:
            return
        record.updated_at = datetime.now(timezone.utc).isoformat()
        if active:
            record.status = "active"
        if url:
            record.last_url = url
        await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
        await self._refresh_owner_ttl(record)

    async def mark_authenticated(self, session_id: str) -> BrowserSessionRecord | None:
        record = await self.get(session_id)
        if not record:
            return None
        record.authenticated = True
        record.updated_at = datetime.now(timezone.utc).isoformat()
        await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
        await self._refresh_owner_ttl(record)
        return record

    async def delete(self, session_id: str) -> bool:
        record = await self.get(session_id)
        await self.release_owner(session_id, record=record)
        return bool(await self._redis.delete(self._key(session_id)))

    async def purge_all(self) -> list[str]:
        """Delete every registered scrape session and owner lock from Redis."""
        session_ids: list[str] = []
        for pattern, prefix in (
            (f"{self.PREFIX}*", self.PREFIX),
            (f"{self.OWNER_PREFIX}*", self.OWNER_PREFIX),
        ):
            keys: list[str | bytes] = []
            scan_iter = getattr(self._redis, "scan_iter", None)
            if scan_iter is not None:
                async for key in scan_iter(match=pattern, count=100):
                    keys.append(key)
            else:
                keys = list(await self._redis.keys(pattern))

            for key in keys:
                raw = key.decode() if isinstance(key, bytes) else str(key)
                if prefix == self.PREFIX:
                    session_id = raw[len(self.PREFIX):]
                    if session_id:
                        session_ids.append(session_id)
                await self._redis.delete(raw)
        return session_ids

    async def record_active(self, session_id: str, elapsed: float) -> None:
        record = await self.get(session_id)
        if not record or elapsed <= 0:
            return
        record.active_seconds += elapsed
        record.updated_at = datetime.now(timezone.utc).isoformat()
        await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
        await self._refresh_owner_ttl(record)

    async def enforce_break_if_due(
        self,
        session_id: str,
        config: AcquisitionSessionConfig,
        *,
        is_cancelled: Any = None,
    ) -> bool:
        """Return 429 when cumulative active time exceeds limit; client waits and retries."""
        del is_cancelled
        record = await self.get(session_id)
        if not record or not config.enabled:
            return False

        tracker = AcquisitionSessionTracker()
        tracker.active_seconds = record.active_seconds
        tracker.sessions_completed = record.acquisition_sessions_completed

        if not tracker.is_break_due(config):
            return False

        now = datetime.now(timezone.utc)
        pause_seconds = config.compute_pause_seconds()

        if pause_seconds <= 0:
            tracker.complete_break()
            record.active_seconds = tracker.active_seconds
            record.acquisition_sessions_completed = tracker.sessions_completed
            record.last_paused_at = None
            record.last_pause_duration_seconds = None
            record.updated_at = now.isoformat()
            await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
            return False

        if record.last_paused_at and record.last_pause_duration_seconds is not None:
            paused_at = datetime.fromisoformat(record.last_paused_at)
            if paused_at.tzinfo is None:
                paused_at = paused_at.replace(tzinfo=timezone.utc)
            elapsed_pause = (now - paused_at).total_seconds()
            remaining = record.last_pause_duration_seconds - elapsed_pause
            if remaining > 0:
                raise AcquisitionPausedError(
                    remaining,
                    session_id=session_id,
                    acquisition_sessions_completed=record.acquisition_sessions_completed,
                )
            tracker.complete_break()
            record.active_seconds = tracker.active_seconds
            record.acquisition_sessions_completed = tracker.sessions_completed
            record.last_paused_at = None
            record.last_pause_duration_seconds = None
            record.updated_at = now.isoformat()
            await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
            return False

        record.last_paused_at = now.isoformat()
        record.last_pause_duration_seconds = pause_seconds
        record.updated_at = now.isoformat()
        await self._redis.set(self._key(session_id), record.model_dump_json(), ex=self._ttl)
        raise AcquisitionPausedError(
            pause_seconds,
            session_id=session_id,
            acquisition_sessions_completed=record.acquisition_sessions_completed,
        )

    @staticmethod
    def acquisition_config_from_request(body: Any, settings: Any) -> AcquisitionSessionConfig:
        return acquisition_config_from_values(
            body.acquisition_session_max_seconds,
            body.acquisition_pause_min_seconds,
            body.acquisition_pause_max_seconds,
            default_max_seconds=settings.acquisition_session_max_seconds,
            default_pause_min_seconds=settings.acquisition_pause_min_seconds,
            default_pause_max_seconds=settings.acquisition_pause_max_seconds,
        )
