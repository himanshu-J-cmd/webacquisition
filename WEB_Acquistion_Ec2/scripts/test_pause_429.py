#!/usr/bin/env python3
"""Verify platform-api forwards orchestrator acquisition pause as HTTP 429."""
from __future__ import annotations

import json
import sys
import time

import requests

BASE = "http://localhost:8000"
API_KEY = "local-admin-api-key-32-chars-minimum"


def main() -> int:
    r = requests.post(
        f"{BASE}/auth/token",
        json={"username": "admin", "password": "admin-password"},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    r.raise_for_status()
    hdrs = {
        "Authorization": f"Bearer {r.json()['access_token']}",
        "X-API-Key": API_KEY,
        "Content-Type": "application/json",
    }

    requests.delete(f"{BASE}/scrape/sessions", headers=hdrs, timeout=60)
    r = requests.post(
        f"{BASE}/scrape/sessions",
        json={
            "url": "https://example.com",
            "username": "pause-test",
            "browser_mode": "default",
            "headless": True,
        },
        headers=hdrs,
        timeout=60,
    )
    r.raise_for_status()
    sid = r.json()["session_id"]
    print(f"session_id={sid}")

    payload = {
        "url": "https://example.com",
        "formats": ["html"],
        "session_id": sid,
        "cache_mode": "skip_all",
        "timeout_ms": 30000,
        "acquisition_session_max_seconds": 1,
        "acquisition_pause_min_seconds": 2,
        "acquisition_pause_max_seconds": 3,
    }

    pause_seen = False
    for i in range(8):
        t0 = time.time()
        resp = requests.post(f"{BASE}/scrape", json=payload, headers=hdrs, timeout=180)
        elapsed = time.time() - t0
        print(f"scrape {i + 1}: HTTP {resp.status_code} in {elapsed:.1f}s")
        print(f"  Retry-After: {resp.headers.get('Retry-After')}")
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        print(f"  body: {json.dumps(body, indent=2)[:900]}")

        if resp.status_code == 429:
            pause_seen = True
            detail = body.get("detail", body) if isinstance(body, dict) else {}
            retry = detail.get("retry_after_seconds") if isinstance(detail, dict) else None
            acquisition_paused = detail.get("acquisition_paused") if isinstance(detail, dict) else None
            print(f"  PAUSE OK acquisition_paused={acquisition_paused} retry_after_seconds={retry}")
            time.sleep(float(retry or resp.headers.get("Retry-After") or 2))
            continue
        if not resp.ok:
            print("FAIL: unexpected error before pause")
            requests.delete(f"{BASE}/scrape/sessions/{sid}", headers=hdrs, timeout=60)
            return 1
        time.sleep(0.3)

    requests.delete(f"{BASE}/scrape/sessions/{sid}", headers=hdrs, timeout=60)

    if pause_seen:
        print("\nPASS: platform-api returned HTTP 429 for acquisition pause")
        return 0
    print("\nFAIL: no HTTP 429 observed")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
