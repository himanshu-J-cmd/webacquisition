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
