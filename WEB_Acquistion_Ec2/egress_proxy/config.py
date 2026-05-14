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
from __future__ import annotations
import json
import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class EgressProxySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    listen_host: str = "0.0.0.0"
    listen_port: int = 8080
    redis_url: str = "redis://redis:6379/0"
    log_level: str = "INFO"
    rate_limit_enabled: bool = False
    target_429_block_enabled: bool = False

    # JSON string: {"example.com": {"requests_per_second": 1, "burst": 3}}
    domain_rate_limits: str = "{}"

    def get_limits(self) -> dict[str, dict]:
        try:
            return json.loads(self.domain_rate_limits)
        except Exception:
            return {}


_settings: EgressProxySettings | None = None


def get_settings() -> EgressProxySettings:
    global _settings
    if _settings is None:
        _settings = EgressProxySettings()
    return _settings
