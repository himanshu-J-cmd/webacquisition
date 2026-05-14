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
from platform_api.services.quota_store import QuotaStore
from platform_api.services.key_store import KeyStore
from shared.exceptions import QuotaExceededError
from unittest.mock import AsyncMock


@pytest.mark.asyncio
async def test_quota_exceeded_raises():
    key_store = AsyncMock(spec=KeyStore)
    key_store.get_quota.return_value = {"quota": 10, "used": 10}
    qs = QuotaStore(key_store)
    with pytest.raises(QuotaExceededError):
        await qs.check_and_increment("some-key")


@pytest.mark.asyncio
async def test_quota_within_limit_increments():
    key_store = AsyncMock(spec=KeyStore)
    key_store.get_quota.return_value = {"quota": 100, "used": 5}
    key_store.increment_usage.return_value = 6
    qs = QuotaStore(key_store)
    await qs.check_and_increment("some-key")
    key_store.increment_usage.assert_called_once_with("some-key")
