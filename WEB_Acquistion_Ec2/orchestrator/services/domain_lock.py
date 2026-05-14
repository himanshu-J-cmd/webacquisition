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
"""Domain-level distributed lock.

In local/dev mode: Redis SET NX EX.
In production: DynamoDB conditional write (enabled via settings.use_dynamodb).
"""
import redis.asyncio as aioredis
from shared.exceptions import DomainLockError


class DomainLockService:
    PREFIX = "domainlock:"

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 3600):
        self._redis = redis_client
        self._ttl = ttl_seconds

    def _key(self, domain: str) -> str:
        return f"{self.PREFIX}{domain}"

    async def acquire(self, domain: str, job_id: str) -> None:
        set_result = await self._redis.set(
            self._key(domain), job_id, nx=True, ex=self._ttl
        )
        if not set_result:
            holder = await self._redis.get(self._key(domain))
            holder_id = holder.decode() if isinstance(holder, bytes) else (holder or "unknown")
            raise DomainLockError(holder_job_id=holder_id, domain=domain)

    async def release(self, domain: str, job_id: str) -> bool:
        current = await self._redis.get(self._key(domain))
        current_str = current.decode() if isinstance(current, bytes) else current
        if current_str == job_id:
            await self._redis.delete(self._key(domain))
            return True
        return False

    async def force_release(self, domain: str) -> bool:
        return bool(await self._redis.delete(self._key(domain)))

    async def get_holder(self, domain: str) -> str | None:
        val = await self._redis.get(self._key(domain))
        return val.decode() if isinstance(val, bytes) else val
