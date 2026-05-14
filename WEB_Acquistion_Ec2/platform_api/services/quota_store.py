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
from platform_api.services.key_store import KeyStore
from shared.exceptions import QuotaExceededError


class QuotaStore:
    def __init__(self, key_store: KeyStore):
        self._key_store = key_store

    async def check_and_increment(self, api_key: str) -> None:
        data = await self._key_store.get_quota(api_key)
        quota = data.get("quota", 0)
        used = data.get("used", 0)
        if used >= quota:
            raise QuotaExceededError(limit=quota, used=used)
        await self._key_store.increment_usage(api_key)
