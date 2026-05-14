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
from abc import ABC, abstractmethod
from shared.types import EnrichRequest, EnrichResponse


class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, req: EnrichRequest) -> str: ...

    def build_response(self, req: EnrichRequest, result: str) -> EnrichResponse:
        return EnrichResponse(result=result, provider=req.provider, model=req.model)
