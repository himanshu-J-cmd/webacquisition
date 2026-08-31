"""In-memory Redis client for local development testing."""
import asyncio
import time
import json
from typing import Optional, Any
from pathlib import Path


class InMemoryRedisClient:
    """Simple in-memory Redis mock with file persistence for local development."""

    def __init__(self, persist: bool = True, persist_file: Optional[Path] = None):
        self._store = {}
        self._expiry = {}
        self._hashes = {}
        self._lists = {}  # Store Redis lists (for lpush/lrange/llen)
        self._lock = asyncio.Lock()
        self._persist_file = self._get_persist_file(persist, persist_file)
        self._load_from_disk()

    async def set(self, key: str, value: Any, ex: Optional[int] = None, nx: bool = False):
        """Set a key-value pair with optional expiry and nx (set-if-not-exists) flag."""
        async with self._lock:
            if nx:
                # Check if key exists and hasn't expired
                if key in self._store:
                    if key not in self._expiry or time.time() <= self._expiry[key]:
                        return None  # Key exists and hasn't expired, don't set
            self._store[key] = value
            if ex:
                self._expiry[key] = time.time() + ex
        await self._save_to_disk()
        return True

    async def get(self, key: str) -> Optional[bytes]:
        """Get a value by key."""
        async with self._lock:
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    del self._store[key]
                    del self._expiry[key]
                    return None
            return self._store.get(key)

    async def delete(self, key: str) -> int:
        """Delete a key. Returns 1 if key existed, 0 otherwise."""
        async with self._lock:
            existed = 1 if key in self._store or key in self._hashes or key in self._lists else 0
            self._store.pop(key, None)
            self._hashes.pop(key, None)
            self._lists.pop(key, None)
            self._expiry.pop(key, None)
        await self._save_to_disk()
        return existed

    async def exists(self, key: str) -> bool:
        """Check if a key exists."""
        async with self._lock:
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    self._store.pop(key, None)
                    self._hashes.pop(key, None)
                    self._lists.pop(key, None)
                    del self._expiry[key]
                    return False
            return key in self._store or key in self._hashes or key in self._lists

    async def ttl(self, key: str) -> int:
        """Get TTL of a key."""
        async with self._lock:
            if key not in self._store and key not in self._hashes and key not in self._lists:
                return -2
            if key in self._expiry:
                ttl = int(self._expiry[key] - time.time())
                return max(-1, ttl)
            return -1

    async def incr(self, key: str) -> int:
        """Increment a key by 1. Returns new value."""
        async with self._lock:
            val = int(self._store.get(key, 0)) + 1
            self._store[key] = val
        await self._save_to_disk()
        return val

    async def reserve_auth_attempt(
        self,
        key: str,
        window_seconds: int,
        attempt_limit: int,
    ) -> bool:
        """Atomically increment an expiring authentication-attempt counter."""
        async with self._lock:
            now = time.time()
            if key in self._expiry and now > self._expiry[key]:
                self._store.pop(key, None)
                self._expiry.pop(key, None)

            attempts = int(self._store.get(key, 0)) + 1
            self._store[key] = attempts
            if attempts == 1:
                self._expiry[key] = now + window_seconds
            allowed = attempts <= attempt_limit

        await self._save_to_disk()
        return allowed

    async def incrby(self, key: str, amount: int) -> int:
        """Increment a key by amount. Returns new value."""
        async with self._lock:
            val = int(self._store.get(key, 0)) + amount
            self._store[key] = val
        await self._save_to_disk()
        return val

    async def hset(self, key: str, mapping: Optional[dict] = None, **kwargs) -> int:
        """Set hash fields. Supports the mapping form used by redis-py."""
        values = {}
        if mapping:
            values.update(mapping)
        values.update(kwargs)
        async with self._lock:
            existing = self._hashes.setdefault(key, {})
            new_fields = sum(1 for field in values if field not in existing)
            existing.update(values)
        await self._save_to_disk()
        return new_fields

    async def hgetall(self, key: str) -> dict:
        """Get all fields for a hash."""
        async with self._lock:
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    self._hashes.pop(key, None)
                    del self._expiry[key]
                    return {}
            return dict(self._hashes.get(key, {}))

    async def hget(self, key: str, field: str):
        """Get a single hash field."""
        async with self._lock:
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    self._hashes.pop(key, None)
                    del self._expiry[key]
                    return None
            return self._hashes.get(key, {}).get(field)

    async def hincrby(self, key: str, field: str, amount: int = 1) -> int:
        """Increment a hash field by amount."""
        async with self._lock:
            existing = self._hashes.setdefault(key, {})
            value = int(existing.get(field, 0)) + amount
            existing[field] = value
        await self._save_to_disk()
        return value

    async def keys(self, pattern: str = "*"):
        """Get keys matching a pattern. Only supports simple * wildcard."""
        async with self._lock:
            all_keys = list(set(self._store.keys()) | set(self._hashes.keys()) | set(self._lists.keys()))
            if pattern == "*":
                return all_keys
            # Simple wildcard matching
            prefix = pattern.rstrip("*")
            return [k for k in all_keys if k.startswith(prefix)]

    async def expire(self, key: str, seconds: int) -> int:
        """Set expiry on a key (string or list). Returns 1 if key exists, 0 otherwise."""
        async with self._lock:
            if key not in self._store and key not in self._hashes and key not in self._lists:
                return 0
            self._expiry[key] = time.time() + seconds
        await self._save_to_disk()
        return 1

    async def lpush(self, key: str, *values) -> int:
        """Push values to the head of a list. Returns new list length."""
        async with self._lock:
            if key not in self._lists:
                self._lists[key] = []
            # LPUSH pushes to the head (prepend)
            for v in reversed(values):
                self._lists[key].insert(0, v)
        await self._save_to_disk()
        return len(self._lists[key])

    async def lrange(self, key: str, start: int, stop: int) -> list:
        """Get range of elements from list. Returns list of elements."""
        async with self._lock:
            # Check expiry
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    self._lists.pop(key, None)
                    del self._expiry[key]
                    return []
            if key not in self._lists:
                return []
            lst = self._lists[key]
            # Python slicing: lrange 0 -1 returns all; lrange 0 4 returns first 5
            if stop == -1:
                return lst[start:]
            return lst[start:stop + 1]

    async def llen(self, key: str) -> int:
        """Get length of list. Returns length or 0 if not found."""
        async with self._lock:
            # Check expiry
            if key in self._expiry:
                if time.time() > self._expiry[key]:
                    self._lists.pop(key, None)
                    del self._expiry[key]
                    return 0
            return len(self._lists.get(key, []))

    async def ping(self) -> bool:
        """Ping the store."""
        return True

    async def aclose(self):
        """Close connection and persist to disk."""
        await self._save_to_disk()

    async def close(self):
        """Close connection and persist to disk."""
        await self._save_to_disk()

    def _load_from_disk(self):
        """Load persisted data from disk."""
        if not self._persist_file or not self._persist_file.exists():
            return
        try:
            with open(self._persist_file, 'r') as f:
                data = json.load(f)
                self._store = {k: v.encode() if isinstance(v, str) else v for k, v in data.get('store', {}).items()}
                self._expiry = data.get('expiry', {})
                self._hashes = data.get('hashes', {})
                self._lists = data.get('lists', {})
        except Exception:
            pass

    async def _save_to_disk(self):
        """Save current state to disk."""
        if not self._persist_file:
            return
        try:
            async with self._lock:
                data = {
                    'store': {k: v.decode() if isinstance(v, bytes) else v for k, v in self._store.items()},
                    'expiry': self._expiry,
                    'hashes': self._hashes,
                    'lists': self._lists
                }
                with open(self._persist_file, 'w') as f:
                    json.dump(data, f)
        except Exception:
            pass

    def _get_persist_file(self, persist: bool, persist_file: Optional[Path]) -> Optional[Path]:
        if not persist:
            return None

        path = persist_file or Path.home() / ".cache" / "agentic_web" / "redis_store.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            return None
