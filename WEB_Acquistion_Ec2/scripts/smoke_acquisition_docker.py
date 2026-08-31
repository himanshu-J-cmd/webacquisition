#!/usr/bin/env python3
"""Smoke-test acquisition session features against local Docker stack."""
from __future__ import annotations

import json
import sys
import time

import requests

BASE = "http://localhost:8000"
AUTH = ("admin", "admin-password")
API_KEY = "local-admin-api-key-32-chars-minimum"
EXAMPLE_URL = "https://example.com"


def _jwt() -> str:
    r = requests.post(
        f"{BASE}/auth/token",
        json={"username": AUTH[0], "password": AUTH[1]},
        headers={"X-API-Key": API_KEY},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def _hdrs(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "X-API-Key": API_KEY}


def test_crawl_acquisition_fields() -> None:
    """Background crawl accepts acquisition fields and exposes them on job status."""
    print("\n=== crawl acquisition fields (background job) ===")
    token = _jwt()
    hdrs = _hdrs(token)
    r = requests.post(
        f"{BASE}/crawl",
        json={
            "seed_url": EXAMPLE_URL,
            "max_pages": 1,
            "acquisition_session_max_seconds": 3600,
            "acquisition_pause_min_seconds": 300,
            "acquisition_pause_max_seconds": 900,
            "delay_min_seconds": 0,
            "delay_max_seconds": 0,
        },
        headers=hdrs,
        timeout=30,
    )
    print(f"start crawl: HTTP {r.status_code}")
    r.raise_for_status()
    job_id = r.json()["job_id"]
    time.sleep(2)
    st = requests.get(f"{BASE}/crawl/{job_id}", headers=hdrs, timeout=30)
    st.raise_for_status()
    job = st.json()["job"]
    print(f"  job_id={job_id} status={job.get('status')}")
    assert job.get("acquisition_sessions_completed") is not None
    print("OK: crawl job accepts acquisition session config")


def test_scrape_session_acquisition_pause() -> None:
    """Session scrapes accumulate active time on example.com; pause fires once threshold exceeded."""
    print("\n=== scrape session acquisition pause (example.com, max_active=1s) ===")
    token = _jwt()
    hdrs = _hdrs(token)

    purge = requests.delete(f"{BASE}/scrape/sessions", headers=hdrs, timeout=60)
    print(f"purge pool: HTTP {purge.status_code}")

    r = requests.post(
        f"{BASE}/scrape/sessions",
        json={
            "url": EXAMPLE_URL,
            "username": "smoke-user",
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
        "url": EXAMPLE_URL,
        "formats": ["html"],
        "session_id": sid,
        "cache_mode": "skip_all",
        "timeout_ms": 30000,
        "acquisition_session_max_seconds": 1,
        "acquisition_pause_min_seconds": 2,
        "acquisition_pause_max_seconds": 3,
    }

    pause_observed = False
    for i in range(6):
        t0 = time.time()
        resp = requests.post(f"{BASE}/scrape", json=payload, headers=hdrs, timeout=180)
        elapsed = time.time() - t0
        print(f"  scrape {i + 1}: HTTP {resp.status_code} in {elapsed:.1f}s")
        if resp.status_code == 429:
            body = resp.json()
            detail = body.get("detail", body)
            retry = detail.get("retry_after_seconds", "?") if isinstance(detail, dict) else "?"
            print(f"    acquisition_paused retry_after={retry}s")
            pause_observed = True
            wait_s = float(retry) if isinstance(retry, (int, float)) else float(
                resp.headers.get("Retry-After") or 2
            )
            time.sleep(wait_s)
            continue
        resp.raise_for_status()
        # Keep scraping until active time triggers acquisition pause.

    if not pause_observed:
        raise SystemExit(
            "FAIL: no acquisition pause observed (expected HTTP 429 after active time accumulates)"
        )

    dr = requests.delete(f"{BASE}/scrape/sessions/{sid}", headers=hdrs, timeout=60)
    dr.raise_for_status()
    print("OK: scrape session pause observed on example.com")


def main() -> int:
    print("=== acquisition docker smoke ===")
    print(f"target: {BASE}")
    h = requests.get(f"{BASE}/health", timeout=10)
    print(f"health: HTTP {h.status_code}")
    h.raise_for_status()

    test_crawl_acquisition_fields()
    test_scrape_session_acquisition_pause()
    print("\n=== ALL ACQUISITION SMOKE TESTS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
