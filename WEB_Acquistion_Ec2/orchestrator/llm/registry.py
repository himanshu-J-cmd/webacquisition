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
from orchestrator.llm.base import LLMProvider
from orchestrator.llm.anthropic_provider import AnthropicProvider
from orchestrator.llm.openai_provider import OpenAIProvider
from orchestrator.llm.ollama_provider import OllamaProvider
from orchestrator.llm.vllm_provider import VLLMProvider
from orchestrator.llm.lmstudio_provider import LMStudioProvider
from shared.exceptions import PlatformError


def get_provider(name: str, settings) -> LLMProvider:
    match name:
        case "anthropic":
            return AnthropicProvider(api_key=settings.anthropic_api_key)
        case "openai":
            return OpenAIProvider(api_key=settings.openai_api_key)
        case "ollama":
            return OllamaProvider(base_url=settings.ollama_base_url)
        case "vllm":
            return VLLMProvider(base_url=settings.vllm_base_url)
        case "lmstudio":
            return LMStudioProvider(base_url=settings.lmstudio_base_url)
        case _:
            raise PlatformError(status_code=400, detail=f"Unknown LLM provider: {name}")
