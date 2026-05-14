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
from shared.types import ExtractedDocument
from shared.cache_keys import l1_key, action_hash
from shared.exceptions import CacheMissError


class L1Cache:
    """Website scrape cache. Key: sha256(url + params + action-hash)."""

    DEFAULT_TTL = 3600 * 6

    def __init__(self, backend: CacheBackend):
        self._backend = backend

    def _make_key(self, url: str, params: dict, actions: list) -> str:
        ah = action_hash(actions) if actions else ""
        return l1_key(url, params, ah)

    async def get(self, url: str, params: dict, actions: list) -> ExtractedDocument | None:
        key = self._make_key(url, params, actions)
        data = await self._backend.get(key)
        if data is None:
            return None
        doc = ExtractedDocument.model_validate(json.loads(data))
        doc.cached = True
        doc.cache_tier = "L1"
        return doc

    async def set(self, url: str, params: dict, actions: list, doc: ExtractedDocument, ttl: int | None = None) -> None:
        key = self._make_key(url, params, actions)
        raw = json.dumps(doc.model_dump()).encode()
        await self._backend.set(key, raw, ttl=ttl or self.DEFAULT_TTL)

    async def require(self, url: str, params: dict, actions: list) -> ExtractedDocument:
        """Used in cache_only mode — raises CacheMissError on miss."""
        doc = await self.get(url, params, actions)
        if doc is None:
            key = self._make_key(url, params, actions)
            raise CacheMissError(key)
        return doc
