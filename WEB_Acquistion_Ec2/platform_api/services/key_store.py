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

    async def seed(self, api_key: str, quota: int) -> bool:
        """Set a specific key in the store. No-op if the key already exists. Returns True if seeded."""
        key = f"{self.PREFIX}{api_key}"
        if await self._redis.exists(key):
            return False
        await self._redis.hset(key, mapping={"quota": quota, "used": 0})
        return True

    async def increment_usage(self, api_key: str) -> int:
        return await self._redis.hincrby(f"{self.PREFIX}{api_key}", "used", 1)
