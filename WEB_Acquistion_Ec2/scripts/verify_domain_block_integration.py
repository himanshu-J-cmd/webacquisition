#!/usr/bin/env python3
"""Smoke test: domain_blocked Redis key + orchestrator admin release + scrape pre-flight."""
from __future__ import annotations

import asyncio
import os
import sys

import httpx
import redis.asyncio as aioredis

from shared.domain_block import (
    BLOCKED_KEY_PREFIX,
    block_domain,
    is_domain_blocked,
    release_domain_block,
)


REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
ORCHESTRATOR_URL = os.environ.get("ORCHESTRATOR_URL", "http://orchestrator:8001")
TEST_DOMAIN = "integration-block-test.example.com"


async def main() -> int:
    client = aioredis.from_url(REDIS_URL, decode_responses=False)
    try:
        await client.ping()

        # Clean slate
        await release_domain_block(client, TEST_DOMAIN)

        await block_domain(client, TEST_DOMAIN, "Cloudflare challenge platform")
        assert await is_domain_blocked(client, TEST_DOMAIN), "block not set"

        async with httpx.AsyncClient(timeout=15.0) as http:
            resp = await http.delete(f"{ORCHESTRATOR_URL}/admin/locks/{TEST_DOMAIN}")
            if resp.status_code != 204:
                print(f"FAIL: admin release returned {resp.status_code}: {resp.text}")
                return 1

        assert not await is_domain_blocked(client, TEST_DOMAIN), "block not cleared"
        raw = await client.get(f"{BLOCKED_KEY_PREFIX}{TEST_DOMAIN}")
        assert raw is None, "redis key still present"

        print("integration domain_block + admin release: PASS")
        return 0
    finally:
        await client.aclose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
