# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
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
        cfg = self._limits.get(domain, {})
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
