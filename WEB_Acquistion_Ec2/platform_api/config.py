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
from functools import lru_cache
from shared.settings import BaseServiceSettings


class PlatformAPISettings(BaseServiceSettings):
    service_name: str = "platform-api"
    host: str = "0.0.0.0"
    port: int = 8000

    orchestrator_url: str = "http://orchestrator:8001"

    default_quota: int = 10000
    admin_api_keys: list[str] = []


@lru_cache
def get_settings() -> PlatformAPISettings:
    return PlatformAPISettings()
