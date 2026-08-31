import aioboto3
from orchestrator.cache import CacheBackend


class S3Backend(CacheBackend):
    def __init__(self, bucket: str, region: str = "us-east-1"):
        self._bucket = bucket
        self._region = region
        self._session = aioboto3.Session()

    def _s3_key(self, key: str) -> str:
        return key if not key.endswith(".json") else key

    async def get(self, key: str) -> bytes | None:
        try:
            async with self._session.client("s3", region_name=self._region) as s3:
                resp = await s3.get_object(Bucket=self._bucket, Key=self._s3_key(key))
                return await resp["Body"].read()
        except Exception:
            return None

    async def set(self, key: str, value: bytes, ttl: int | None = None) -> None:
        extra: dict = {}
        if ttl:
            from datetime import datetime, timezone, timedelta
            expires = datetime.now(timezone.utc) + timedelta(seconds=ttl)
            extra["Expires"] = expires
        async with self._session.client("s3", region_name=self._region) as s3:
            await s3.put_object(Bucket=self._bucket, Key=self._s3_key(key), Body=value, **extra)

    async def delete(self, key: str) -> None:
        async with self._session.client("s3", region_name=self._region) as s3:
            await s3.delete_object(Bucket=self._bucket, Key=self._s3_key(key))
