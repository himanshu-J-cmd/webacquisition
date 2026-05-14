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
import anthropic
from orchestrator.llm.base import LLMProvider
from shared.types import EnrichRequest
from shared.exceptions import PlatformError


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str):
        self._client = anthropic.AsyncAnthropic(api_key=api_key)

    async def complete(self, req: EnrichRequest) -> str:
        try:
            message = await self._client.messages.create(
                model=req.model,
                max_tokens=4096,
                messages=[{"role": "user", "content": f"{req.prompt}\n\n{req.content}"}],
            )
            return message.content[0].text
        except anthropic.APIStatusError as exc:
            raise PlatformError(
                status_code=502,
                detail=f"anthropic error {exc.status_code}: {exc.message}",
            )
