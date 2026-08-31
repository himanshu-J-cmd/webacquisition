"""Token-bucket rate limiter backed by Redis.

Each domain gets its own bucket.  Buckets refill at `rps` tokens/second
up to a max of `burst`.  A request costs one token.
"""
import time
import redis


class RateLimiter:
    PREFIX = "ratelimit:"

    def __init__(self, redis_client: redis.Redis, default_rps: float = 1.0, default_burst: int = 3):
        self._redis = redis_client
        self._default_rps = default_rps
        self._default_burst = default_burst
        self._limits: dict[str, dict] = {}

    def configure_domain(self, domain: str, rps: float, burst: int) -> None:
        self._limits[domain] = {"rps": rps, "burst": burst}

    def _params(self, domain: str) -> tuple[float, int]:
        cfg = self._limits.get(domain)
        if not cfg:
            labels = domain.split(".")
            for i in range(1, len(labels)):
                cfg = self._limits.get("*." + ".".join(labels[i:]))
                if cfg:
                    break
        if not cfg:
            return self._default_rps, self._default_burst
        return cfg.get("rps", self._default_rps), cfg.get("burst", self._default_burst)

    def check_and_consume(self, domain: str) -> bool:
        """Returns True if the request is allowed, False if it should be rejected (430)."""
        rps, burst = self._params(domain)
        key = f"{self.PREFIX}{domain}"
        now = time.time()

        pipe = self._redis.pipeline()
        pipe.hgetall(key)
        results = pipe.execute()
        bucket = results[0]

        if bucket:
            tokens = float(bucket.get(b"tokens", bucket.get("tokens", burst)))
            last_refill = float(bucket.get(b"last_refill", bucket.get("last_refill", now)))
        else:
            tokens = float(burst)
            last_refill = now

        elapsed = now - last_refill
        tokens = min(burst, tokens + elapsed * rps)

        if tokens < 1:
            return False

        tokens -= 1
        self._redis.hset(key, mapping={"tokens": tokens, "last_refill": now})
        self._redis.expire(key, 3600)
        return True
