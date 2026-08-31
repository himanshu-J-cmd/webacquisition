import json
from datetime import datetime, timezone

from orchestrator.cache import CacheBackend
from shared.types import ExtractedDocument
from shared.cache_keys import l1_key, action_hash
from shared.exceptions import CacheMissError

# Default content-cache retention for OEM action HTML (90 days).
DEFAULT_L1_TTL_SECONDS = 90 * 24 * 3600


class L1Cache:
    """Website / action-result HTML cache.

    Key: ``{oem}/{cache_period}/…/{node_id}_{step_id}.json`` when context is set;
    otherwise sha256(url + params + action-hash) for legacy scrapes.
    """

    DEFAULT_TTL = DEFAULT_L1_TTL_SECONDS

    def __init__(
        self,
        backend: CacheBackend,
        storage_security=None,
        *,
        default_ttl_seconds: int | None = None,
        encrypt: bool = False,  # ignored; kept for backward-compatible call sites
    ):
        self._backend = backend
        # Legacy read-only: decrypt old envelope-wrapped entries if present.
        self._storage_security = storage_security
        self._default_ttl = (
            default_ttl_seconds if default_ttl_seconds is not None else self.DEFAULT_TTL
        )

    def _make_key(
        self,
        url: str,
        params: dict,
        actions: list,
        cache_context: dict | None = None,
    ) -> str:
        ah = action_hash(actions) if actions else ""
        return l1_key(url, params, ah, cache_context=cache_context)

    async def get(
        self,
        url: str,
        params: dict,
        actions: list,
        cache_context: dict | None = None,
    ) -> ExtractedDocument | None:
        key = self._make_key(url, params, actions, cache_context=cache_context)
        data = await self._backend.get(key)
        if data is None:
            return None
        payload = json.loads(data)
        if isinstance(payload, dict) and payload.get("_encrypted_cache") is True:
            if not self._storage_security:
                return None
            payload = await self._storage_security.decrypt_document(payload["envelope"])
        doc = ExtractedDocument.model_validate(payload)
        doc.cached = True
        doc.cache_tier = "L1"
        return doc

    async def set(
        self,
        url: str,
        params: dict,
        actions: list,
        doc: ExtractedDocument,
        ttl: int | None = None,
        cache_context: dict | None = None,
    ) -> None:
        key = self._make_key(url, params, actions, cache_context=cache_context)
        if not (doc.fetched_at or "").strip():
            doc = doc.model_copy(
                update={"fetched_at": datetime.now(timezone.utc).isoformat()}
            )
        payload = doc.model_dump()
        raw = json.dumps(payload).encode()
        await self._backend.set(key, raw, ttl=ttl if ttl is not None else self._default_ttl)

    async def require(
        self,
        url: str,
        params: dict,
        actions: list,
        cache_context: dict | None = None,
    ) -> ExtractedDocument:
        """Used in cache_only mode — raises CacheMissError on miss."""
        doc = await self.get(url, params, actions, cache_context=cache_context)
        if doc is None:
            key = self._make_key(url, params, actions, cache_context=cache_context)
            raise CacheMissError(key)
        return doc
