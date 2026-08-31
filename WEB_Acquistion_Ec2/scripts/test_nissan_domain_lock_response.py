#!/usr/bin/env python3
"""Test domain-lock 531 responses for nissan.oempartsonline.com on localhost."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:8000"
EGRESS = "http://localhost:8080"
API_KEY = "local-admin-api-key-32-chars-minimum"
DOMAIN = "nissan.oempartsonline.com"
URL = "https://nissan.oempartsonline.com/oem-parts/nissan-seat-back-assembly-886503yu2a"

TEST_REASONS = [
    ("Cloudflare challenge form", "cloudflare"),
    ("Target site rate-limited (429 detected). Platform issued hard stop.", "rate_limit"),
    ("HTTP 403 with short response body", "http_403"),
]


def docker_redis(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "redis", "redis-cli", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )


def auth_headers() -> dict:
    r = requests.post(
        f"{BASE}/auth/token",
        json={"username": "admin", "password": "admin-password"},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    r.raise_for_status()
    return {
        "Authorization": f"Bearer {r.json()['access_token']}",
        "X-API-Key": API_KEY,
        "Content-Type": "application/json",
    }


def release_block(hdrs: dict) -> None:
    requests.post(f"{BASE}/admin/locks/{DOMAIN}/release", headers=hdrs, timeout=30)


def test_scrape_preflight(hdrs: dict, reason: str, expected_type: str) -> None:
    docker_redis("SET", f"domain_blocked:{DOMAIN}", reason)
    resp = requests.post(
        f"{BASE}/scrape",
        json={"url": URL, "formats": ["html"], "cache_mode": "skip_all", "timeout_ms": 30000},
        headers=hdrs,
        timeout=60,
    )
    print(f"\n--- scrape preflight (reason={reason!r}) ---")
    print(f"HTTP {resp.status_code}")
    body = resp.json()
    print(json.dumps(body, indent=2))

    assert resp.status_code == 531, f"expected 531, got {resp.status_code}"
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        block_reason = detail.get("block_reason") or detail.get("detail")
        block_type = detail.get("block_type")
    else:
        block_reason = body.get("block_reason") or detail
        block_type = body.get("block_type")

    assert block_reason == reason, f"block_reason mismatch: {block_reason!r}"
    assert block_type == expected_type, f"block_type mismatch: {block_type!r} (expected {expected_type})"
    print("PASS: scrape preflight returned exact detection reason")


def test_egress_preflight(reason: str, expected_type: str) -> None:
    docker_redis("SET", f"domain_blocked:{DOMAIN}", reason)
    resp = requests.get(
        URL,
        proxies={"http": EGRESS, "https": EGRESS},
        timeout=30,
        verify=False,
    )
    print(f"\n--- egress preflight (reason={reason!r}) ---")
    print(f"HTTP {resp.status_code}")
    body = resp.json()
    print(json.dumps(body, indent=2))

    assert resp.status_code == 531, f"expected 531, got {resp.status_code}"
    assert body.get("reason") == reason, f"reason mismatch: {body.get('reason')!r}"
    assert body.get("block_type") == expected_type
    assert body.get("domain") == DOMAIN
    print("PASS: egress proxy returned exact detection reason")


def main() -> int:
    requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]

    try:
        hdrs = auth_headers()
    except Exception as exc:
        print(f"FAIL: auth — {exc}")
        return 1

    release_block(hdrs)
    docker_redis("DEL", f"domain_blocked:{DOMAIN}")

    failed = 0
    for reason, block_type in TEST_REASONS:
        try:
            test_scrape_preflight(hdrs, reason, block_type)
            release_block(hdrs)
        except AssertionError as exc:
            print(f"FAIL: {exc}")
            failed += 1
        except Exception as exc:
            print(f"ERROR: {exc}")
            failed += 1

    # Egress proxy path (one representative reason)
    try:
        test_egress_preflight(TEST_REASONS[0][0], TEST_REASONS[0][1])
    except AssertionError as exc:
        print(f"FAIL egress: {exc}")
        failed += 1
    except Exception as exc:
        print(f"ERROR egress: {exc}")
        failed += 1
    finally:
        release_block(hdrs)
        docker_redis("DEL", f"domain_blocked:{DOMAIN}")

    if failed:
        print(f"\n{failed} test(s) FAILED")
        return 1

    print("\nAll Nissan domain-lock response tests PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
