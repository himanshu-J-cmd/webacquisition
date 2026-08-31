import json
from orchestrator.cache import CacheBackend
from shared.types import EnrichResponse
from shared.cache_keys import l2_key
from shared.exceptions import CacheMissError


class L2Cache:
    """LLM response cache. Key: /{provider}/{model}/{version}/{sha256(prompt+content)}.json"""

    DEFAULT_TTL = 3600 * 24 * 7

    def __init__(self, backend: CacheBackend, storage_security=None):
        self._backend = backend
        self._storage_security = storage_security

    async def get(self, provider: str, model: str, version: str, prompt: str, content: str) -> EnrichResponse | None:
        key = l2_key(provider, model, version, prompt, content)
        data = await self._backend.get(key)
        if data is None:
            return None
        payload = json.loads(data)
        if isinstance(payload, dict) and payload.get("_encrypted_cache") is True:
            if not self._storage_security:
                return None
            payload = await self._storage_security.decrypt_document(payload["envelope"])
        resp = EnrichResponse.model_validate(payload)
        resp.cached = True
        return resp

    async def set(self, provider: str, model: str, version: str, prompt: str, content: str, resp: EnrichResponse) -> None:
        key = l2_key(provider, model, version, prompt, content)
        payload = resp.model_dump()
        if self._storage_security:
            envelope = await self._storage_security.encrypt_document(payload)
            payload = {"_encrypted_cache": True, "cache_type": "L2", "envelope": envelope}
        raw = json.dumps(payload).encode()
        await self._backend.set(key, raw, ttl=self.DEFAULT_TTL)

    async def require(self, provider: str, model: str, version: str, prompt: str, content: str) -> EnrichResponse:
        result = await self.get(provider, model, version, prompt, content)
        if result is None:
            key = l2_key(provider, model, version, prompt, content)
            raise CacheMissError(key)
        return result
