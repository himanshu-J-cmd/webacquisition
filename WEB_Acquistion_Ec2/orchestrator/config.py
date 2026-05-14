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


class OrchestratorSettings(BaseServiceSettings):
    service_name: str = "orchestrator"
    host: str = "0.0.0.0"
    port: int = 8001

    firecrawl_url: str = "http://firecrawl:3002"
    browser_service_url: str = "http://browser-service:8002"
    egress_proxy_url: str = "http://egress-proxy:8080"

    domain_lock_ttl_seconds: int = 3600
    job_state_ttl_seconds: int = 86400

    default_per_domain_delay_ms: int = 1000
    max_auth_retries: int = 1

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    ollama_base_url: str = "http://ollama:11434"
    vllm_base_url: str = "http://vllm:8000"
    lmstudio_base_url: str = "http://host.docker.internal:1234"


@lru_cache
def get_settings() -> OrchestratorSettings:
    return OrchestratorSettings()
