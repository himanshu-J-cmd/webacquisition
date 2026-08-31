import secrets
import redis.asyncio as aioredis


class KeyStore:
    PREFIX = "apikey:"

    def __init__(self, redis_client: aioredis.Redis, default_quota: int):
        self._redis = redis_client
        self._default_quota = default_quota

    async def validate(self, api_key: str) -> bool:
        return bool(await self._redis.exists(f"{self.PREFIX}{api_key}"))

    async def create(self, quota: int | None = None) -> str:
        key = secrets.token_urlsafe(32)
        q = quota if quota is not None else self._default_quota
        await self._redis.hset(f"{self.PREFIX}{key}", mapping={"quota": q, "used": 0})
        return key

    async def get_quota(self, api_key: str) -> dict:
        data = await self._redis.hgetall(f"{self.PREFIX}{api_key}")
        if not data:
            return {}
        return {
            "quota": int(data.get(b"quota", data.get("quota", 0))),
            "used": int(data.get(b"used", data.get("used", 0))),
        }

    async def revoke(self, api_key: str) -> bool:
        return bool(await self._redis.delete(f"{self.PREFIX}{api_key}"))

    async def seed(self, api_key: str, quota: int, *, is_admin: bool = False) -> bool:
        """Create a key or ensure an existing admin key has ``is_admin`` set.

        Returns True only when a new key is created. If the key already exists
        and *is_admin* is True but the admin flag is missing (e.g. manual Redis
        seed), upgrades the key in place.
        """
        key = f"{self.PREFIX}{api_key}"
        if await self._redis.exists(key):
            if is_admin and not await self.is_admin(api_key):
                await self._redis.hset(key, mapping={"is_admin": 1})
            return False
        mapping: dict = {"quota": quota, "used": 0}
        if is_admin:
            mapping["is_admin"] = 1
        await self._redis.hset(key, mapping=mapping)
        return True

    async def is_admin(self, api_key: str) -> bool:
        """Return True if this key was bootstrapped with admin privileges."""
        val = await self._redis.hget(f"{self.PREFIX}{api_key}", "is_admin")
        return val in (b"1", "1", 1)

    async def increment_usage(self, api_key: str) -> int:
        return await self._redis.hincrby(f"{self.PREFIX}{api_key}", "used", 1)
