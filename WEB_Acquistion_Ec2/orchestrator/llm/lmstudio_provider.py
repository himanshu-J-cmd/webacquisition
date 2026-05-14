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
from openai import AsyncOpenAI
from orchestrator.llm.base import LLMProvider
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


class LMStudioProvider(LLMProvider):
    """LM Studio exposes an OpenAI-compatible local API."""

    def __init__(self, base_url: str = "http://host.docker.internal:1234/v1"):
        self._client = AsyncOpenAI(api_key="lm-studio", base_url=base_url)

    async def complete(self, req: EnrichRequest) -> str:
        try:
            resp = await self._client.chat.completions.create(
                model=req.model,
                messages=[{"role": "user", "content": f"{req.prompt}\n\n{req.content}"}],
            )
            return resp.choices[0].message.content or ""
        except Exception as exc:
            raise PlatformError(status_code=502, detail=f"lmstudio error: {exc}")
