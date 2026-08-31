import os
import time
import json
import aiofiles
from pathlib import Path
from orchestrator.cache import CacheBackend


class LocalFSBackend(CacheBackend):
    def __init__(self, base_dir: str):
        self._base = Path(base_dir)
        self._base.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if "/" in key:
            path = self._base / key
            path.parent.mkdir(parents=True, exist_ok=True)
            return path
        safe = key.replace(":", "_")
        return self._base / f"{safe}.cache"

    def _meta_path(self, key: str) -> Path:
        if "/" in key:
            return Path(f"{self._path(key)}.meta")
        safe = key.replace(":", "_")
        return self._base / f"{safe}.meta"

    async def get(self, key: str) -> bytes | None:
        path = self._path(key)
        meta_path = self._meta_path(key)
        if not path.exists():
            return None
        if meta_path.exists():
            async with aiofiles.open(meta_path, "r") as f:
                meta = json.loads(await f.read())
            if meta.get("expires") and time.time() > meta["expires"]:
                path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
                return None
        async with aiofiles.open(path, "rb") as f:
            return await f.read()

    async def set(self, key: str, value: bytes, ttl: int | None = None) -> None:
        path = self._path(key)
        meta_path = self._meta_path(key)
        async with aiofiles.open(path, "wb") as f:
            await f.write(value)
        if ttl:
            meta = {"expires": time.time() + ttl}
            async with aiofiles.open(meta_path, "w") as f:
                await f.write(json.dumps(meta))

    async def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
        self._meta_path(key).unlink(missing_ok=True)
