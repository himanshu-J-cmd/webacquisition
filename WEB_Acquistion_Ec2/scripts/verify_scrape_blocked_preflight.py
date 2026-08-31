#!/usr/bin/env python3
"""End-to-end: blocked domain -> scrape 531 -> admin release."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:8000"
API_KEY = "local-admin-api-key-32-chars-minimum"
DOMAIN = "example.com"
URL = "https://example.com/"


def docker_redis(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "redis", "redis-cli", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )


def main() -> int:
    r = requests.post(
        f"{BASE}/auth/token",
        json={"username": "admin", "password": "admin-password"},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    if r.status_code != 200:
        print(f"FAIL: auth {r.status_code} {r.text}")
        return 1

    hdrs = {
        "Authorization": f"Bearer {r.json()['access_token']}",
        "X-API-Key": API_KEY,
        "Content-Type": "application/json",
    }

    docker_redis("SET", f"domain_blocked:{DOMAIN}", "Cloudflare challenge")

    resp = requests.post(
        f"{BASE}/scrape",
        json={"url": URL, "formats": ["html"], "cache_mode": "skip_all", "timeout_ms": 30000},
        headers=hdrs,
        timeout=60,
    )
    print(f"scrape status: {resp.status_code}")
    print(f"body: {json.dumps(resp.json(), indent=2)[:500]}")
    if resp.status_code != 531:
        print("FAIL: expected HTTP 531 for blocked domain")
        return 1

    rel = requests.post(f"{BASE}/admin/locks/{DOMAIN}/release", headers=hdrs, timeout=30)
    print(f"release status: {rel.status_code}")
    if rel.status_code != 204:
        print(f"FAIL: admin release {rel.status_code} {rel.text}")
        return 1

    get = docker_redis("GET", f"domain_blocked:{DOMAIN}")
    if get.stdout.strip() not in ("", "(nil)"):
        print(f"FAIL: domain block still set: {get.stdout!r}")
        return 1

    print("scrape pre-flight 531 + admin release: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
