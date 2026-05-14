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
import pytest
from unittest.mock import AsyncMock
from orchestrator.services.domain_lock import DomainLockService
from shared.exceptions import DomainLockError


@pytest.mark.asyncio
async def test_acquire_succeeds_when_free():
    redis = AsyncMock()
    redis.set.return_value = True
    svc = DomainLockService(redis, ttl_seconds=60)
    await svc.acquire("example.com", "job-1")
    redis.set.assert_called_once()


@pytest.mark.asyncio
async def test_acquire_raises_409_when_locked():
    redis = AsyncMock()
    redis.set.return_value = None
    redis.get.return_value = b"job-already"
    svc = DomainLockService(redis, ttl_seconds=60)
    with pytest.raises(DomainLockError) as exc_info:
        await svc.acquire("example.com", "job-new")
    assert exc_info.value.holder_job_id == "job-already"
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_release_only_by_owner():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    result = await svc.release("example.com", "job-1")
    assert result is True
    redis.delete.assert_called_once()


@pytest.mark.asyncio
async def test_release_by_non_owner_returns_false():
    redis = AsyncMock()
    redis.get.return_value = b"job-1"
    svc = DomainLockService(redis, ttl_seconds=60)
    result = await svc.release("example.com", "job-2")
    assert result is False
