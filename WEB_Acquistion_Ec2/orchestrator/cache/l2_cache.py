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
import json
from orchestrator.cache import CacheBackend
from shared.types import EnrichResponse
from shared.cache_keys import l2_key
from shared.exceptions import CacheMissError


class L2Cache:
    """LLM response cache. Key: /{provider}/{model}/{version}/{sha256(prompt+content)}.json"""

    DEFAULT_TTL = 3600 * 24 * 7

    def __init__(self, backend: CacheBackend):
        self._backend = backend

    async def get(self, provider: str, model: str, version: str, prompt: str, content: str) -> EnrichResponse | None:
        key = l2_key(provider, model, version, prompt, content)
        data = await self._backend.get(key)
        if data is None:
            return None
        resp = EnrichResponse.model_validate(json.loads(data))
        resp.cached = True
        return resp

    async def set(self, provider: str, model: str, version: str, prompt: str, content: str, resp: EnrichResponse) -> None:
        key = l2_key(provider, model, version, prompt, content)
        raw = json.dumps(resp.model_dump()).encode()
        await self._backend.set(key, raw, ttl=self.DEFAULT_TTL)

    async def require(self, provider: str, model: str, version: str, prompt: str, content: str) -> EnrichResponse:
        result = await self.get(provider, model, version, prompt, content)
        if result is None:
            key = l2_key(provider, model, version, prompt, content)
            raise CacheMissError(key)
        return result
