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
import os
import time
import json
import aiofiles
from pathlib import Path
from orchestrator.cache import CacheBackend


class LocalFSBackend(CacheBackend):
    def __init__(self, base_dir: str):
        self._base = Path(base_dir)
        self._base.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = key.replace("/", "_").replace(":", "_")
        return self._base / f"{safe}.cache"

    def _meta_path(self, key: str) -> Path:
        safe = key.replace("/", "_").replace(":", "_")
        return self._base / f"{safe}.meta"

    async def get(self, key: str) -> bytes | None:
        path = self._path(key)
        meta_path = self._meta_path(key)
        if not path.exists():
            return None
        if meta_path.exists():
            async with aiofiles.open(meta_path, "r") as f:
                meta = json.loads(await f.read())
            if meta.get("expires") and time.time() > meta["expires"]:
                path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
                return None
        async with aiofiles.open(path, "rb") as f:
            return await f.read()

    async def set(self, key: str, value: bytes, ttl: int | None = None) -> None:
        path = self._path(key)
        meta_path = self._meta_path(key)
        async with aiofiles.open(path, "wb") as f:
            await f.write(value)
        if ttl:
            meta = {"expires": time.time() + ttl}
            async with aiofiles.open(meta_path, "w") as f:
                await f.write(json.dumps(meta))

    async def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
        self._meta_path(key).unlink(missing_ok=True)
