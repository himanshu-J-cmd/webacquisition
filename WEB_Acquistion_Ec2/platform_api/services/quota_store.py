from platform_api.services.key_store import KeyStore
from shared.exceptions import QuotaExceededError


class QuotaStore:
    def __init__(self, key_store: KeyStore):
        self._key_store = key_store

    async def check_and_increment(self, api_key: str) -> None:
        data = await self._key_store.get_quota(api_key)
        quota = data.get("quota", 0)
        used = data.get("used", 0)
        if used >= quota:
            raise QuotaExceededError(limit=quota, used=used)
        await self._key_store.increment_usage(api_key)
