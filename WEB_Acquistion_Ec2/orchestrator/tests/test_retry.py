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
from orchestrator.services.retry import TokenRefreshService


@pytest.mark.asyncio
async def test_first_auth_failure_allows_retry():
    redis = AsyncMock()
    svc = TokenRefreshService(redis, secrets_loader=None)
    should_retry = await svc.handle_auth_failure("example.com")
    assert should_retry is True


@pytest.mark.asyncio
async def test_second_auth_failure_stops_retry():
    redis = AsyncMock()
    svc = TokenRefreshService(redis, secrets_loader=None)
    await svc.handle_auth_failure("example.com")
    should_retry = await svc.handle_auth_failure("example.com")
    assert should_retry is False


@pytest.mark.asyncio
async def test_get_token_decodes_bytes():
    redis = AsyncMock()
    redis.get.return_value = b"my-token"
    svc = TokenRefreshService(redis, secrets_loader=None)
    token = await svc.get_token("example.com")
    assert token == "my-token"
