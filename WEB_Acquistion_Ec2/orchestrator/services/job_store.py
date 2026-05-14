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
import json
import uuid
from datetime import datetime, timezone
import redis.asyncio as aioredis
from shared.types import CrawlJob


class JobStore:
    PREFIX = "job:"

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 86400):
        self._redis = redis_client
        self._ttl = ttl_seconds

    def _key(self, job_id: str) -> str:
        return f"{self.PREFIX}{job_id}"

    async def create(self, seed_url: str, pages: list[str], job_id: str | None = None) -> CrawlJob:
        now = datetime.now(timezone.utc).isoformat()
        job = CrawlJob(
            job_id=job_id or str(uuid.uuid4()),
            seed_url=seed_url,
            status="pending",
            total_pages=len(pages),
            pages=pages,
            created_at=now,
            updated_at=now,
        )
        await self._redis.set(self._key(job.job_id), job.model_dump_json(), ex=self._ttl)
        return job

    async def get(self, job_id: str) -> CrawlJob | None:
        data = await self._redis.get(self._key(job_id))
        if not data:
            return None
        return CrawlJob.model_validate_json(data)

    async def update(self, job: CrawlJob) -> None:
        job.updated_at = datetime.now(timezone.utc).isoformat()
        await self._redis.set(self._key(job.job_id), job.model_dump_json(), ex=self._ttl)

    async def delete(self, job_id: str) -> bool:
        return bool(await self._redis.delete(self._key(job_id)))
