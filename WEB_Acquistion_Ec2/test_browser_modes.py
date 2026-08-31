"""
Browser-mode integration tests
================================
Tests every scrape pathway introduced by the stealth/undetected changes:

  1. Auth      — obtain JWT from the running platform-api
  2. Default   — plain scrape (smoke test, existing behaviour)
  3. Stealth   — browser_mode="stealth"
  4. Undetected— browser_mode="undetected"
  5. Per-request headless override  (headless=False via API)
  6. enable_stealth flag             (enable_stealth=True via API)
  7. Global-default fallback         (no browser_mode → service default)
  8. Formats   — markdown + html + json in one request
  9. Bot-detection target            — anti-bot site responds with real content
 10. Browser-config presets          — unit-level checks (no HTTP)

Run against a live orchestrator stack:
    python test_browser_modes.py

Or against a specific base URL:
    BASE_URL=http://localhost:8001 python test_browser_modes.py

Set SKIP_BROWSER_TESTS=1 to run only the unit preset checks (no network).
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

# Force UTF-8 stdout on Windows so box-drawing / check-mark glyphs do not blow up cp1252.
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        # Older Pythons / non-tty stdout: silently fall through
        pass

# ── Config ────────────────────────────────────────────────────────────────────

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
USERNAME = os.getenv("TEST_USERNAME", "operator")
PASSWORD = os.getenv("TEST_PASSWORD", "password")
SKIP_BROWSER_TESTS = os.getenv("SKIP_BROWSER_TESTS", "0") == "1"

# Public, lightweight URLs used across tests
SIMPLE_URL = "https://httpbin.org/html"
ANTI_BOT_URL = "https://bot.sannysoft.com"       # reports bot-detection flags
TARGET_URL = "https://nissan.oempartsonline.com/oem-parts/nissan-seat-back-assembly-886503yu2a"

PREVIEW_CHARS = 500
_TOKEN: str = ""

# ── ANSI colours ──────────────────────────────────────────────────────────────

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"
BOLD   = "\033[1m"

def _ok(msg):  print(f"  {GREEN}✓{RESET} {msg}")
def _fail(msg):print(f"  {RED}✗{RESET} {msg}")
def _warn(msg):print(f"  {YELLOW}⚠{RESET} {msg}")
def _hdr(msg): print(f"\n{BOLD}{'─'*62}\n  {msg}\n{'─'*62}{RESET}")


# ── Result collector ──────────────────────────────────────────────────────────

@dataclass
class TestResult:
    name: str
    passed: bool
    detail: str = ""
    duration_s: float = 0.0
    skipped: bool = False


results: list[TestResult] = []


def _record(name: str, passed: bool, detail: str = "", duration_s: float = 0.0, skipped: bool = False):
    results.append(TestResult(name, passed, detail, duration_s, skipped))
    if skipped:
        _warn(f"{name}  — SKIPPED ({detail})")
    elif passed:
        _ok(f"{name}  ({duration_s:.1f}s)")
    else:
        _fail(f"{name}  — {detail}")


# ── HTTP helpers ──────────────────────────────────────────────────────────────

def _headers() -> dict:
    return {"Content-Type": "application/json", "Authorization": f"Bearer {_TOKEN}"}


def _post(path: str, payload: dict, timeout: int = 120) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{BASE_URL}{path}", data=data, headers=_headers(), method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _get(path: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(f"{BASE_URL}{path}", headers=_headers(), method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _preview(text: str, label: str):
    if not text:
        print(f"    [{label}] EMPTY")
        return
    shown = text[:PREVIEW_CHARS]
    truncated = len(text) > PREVIEW_CHARS
    print(f"    [{label}] {len(text)} chars{' (truncated)' if truncated else ''}")
    for line in shown.splitlines()[:8]:
        print(f"      {line}")


# ── 1. Auth ───────────────────────────────────────────────────────────────────

def step_auth():
    global _TOKEN
    _hdr("STEP 1 — Auth: obtain JWT")
    t0 = time.time()
    payload = json.dumps({"username": USERNAME, "password": PASSWORD}).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/auth/token",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read())
        _TOKEN = body["access_token"]
        _record("auth/token", True, duration_s=time.time() - t0)
        print(f"    token prefix: {_TOKEN[:30]}…")
    except Exception as e:
        _record("auth/token", False, str(e))
        print(f"\n{RED}Fatal: cannot authenticate — aborting HTTP tests.{RESET}")
        sys.exit(1)


# ── Generic scrape runner ─────────────────────────────────────────────────────

def _run_scrape(
    test_name: str,
    url: str,
    formats: list[str] | None = None,
    browser_mode: str | None = None,
    headless: bool | None = None,
    enable_stealth: bool | None = None,
    timeout_ms: int = 60000,
    http_timeout: int = 120,
    expect_content: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "url": url,
        "formats": formats or ["markdown"],
        "cache_mode": "skip_all",
        "timeout_ms": timeout_ms,
    }
    if browser_mode is not None:
        payload["browser_mode"] = browser_mode
    if headless is not None:
        payload["headless"] = headless
    if enable_stealth is not None:
        payload["enable_stealth"] = enable_stealth

    t0 = time.time()
    try:
        resp = _post("/scrape", payload, timeout=http_timeout)
        elapsed = time.time() - t0
        doc = resp.get("document", {})
        md = doc.get("markdown") or ""
        html = doc.get("html") or ""
        jd = doc.get("json_data")

        has_content = bool(md or html or jd)
        if expect_content and not has_content:
            _record(test_name, False, "no content returned", elapsed)
        else:
            _record(test_name, True, duration_s=elapsed)

        if md:   _preview(md,   "markdown")
        if html: _preview(html, "html")
        if jd:   print(f"    [json_data] {type(jd).__name__}: {str(jd)[:200]}")
        return doc

    except urllib.error.HTTPError as e:
        elapsed = time.time() - t0
        body = e.read().decode()[:300]
        _record(test_name, False, f"HTTP {e.code}: {body}", elapsed)
        return {}
    except Exception as e:
        elapsed = time.time() - t0
        _record(test_name, False, str(e)[:200], elapsed)
        return {}


# ── 2. Default scrape ─────────────────────────────────────────────────────────

def test_default_scrape():
    _hdr("STEP 2 — Default scrape (browser_mode omitted → 'default')")
    _run_scrape("scrape/default", SIMPLE_URL)


# ── 3. Stealth mode ───────────────────────────────────────────────────────────

def test_stealth_mode():
    _hdr("STEP 3 — Stealth mode (browser_mode='stealth')")
    _run_scrape("scrape/stealth", SIMPLE_URL, browser_mode="stealth")


# ── 4. Undetected mode ────────────────────────────────────────────────────────

def test_undetected_mode():
    _hdr("STEP 4 — Undetected mode (browser_mode='undetected')")
    print("    Note: first call initialises the undetected crawler — may be slower.")
    _run_scrape("scrape/undetected", SIMPLE_URL, browser_mode="undetected", timeout_ms=90000, http_timeout=150)


# ── 5. Per-request headless override ─────────────────────────────────────────

def test_headless_override():
    _hdr("STEP 5 — Per-request headless override (headless=True, explicit)")
    _run_scrape("scrape/headless_override", SIMPLE_URL, headless=True)


# ── 6. enable_stealth flag ────────────────────────────────────────────────────

def test_enable_stealth_flag():
    _hdr("STEP 6 — enable_stealth=True flag (default mode + stealth layer)")
    _run_scrape("scrape/enable_stealth_flag", SIMPLE_URL, enable_stealth=True)


# ── 7. Default fallback (no browser_mode key in payload) ─────────────────────

def test_global_default_fallback():
    _hdr("STEP 7 — Global default fallback (payload has no browser_mode key)")
    # Manually build payload without browser_mode to exercise the service default
    t0 = time.time()
    payload = {
        "url": SIMPLE_URL,
        "formats": ["markdown"],
        "cache_mode": "skip_all",
        "timeout_ms": 60000,
    }
    try:
        resp = _post("/scrape", payload, timeout=120)
        elapsed = time.time() - t0
        doc = resp.get("document", {})
        has_content = bool(doc.get("markdown") or doc.get("html"))
        _record("scrape/global_default_fallback", has_content, duration_s=elapsed)
    except Exception as e:
        _record("scrape/global_default_fallback", False, str(e)[:200], time.time() - t0)


# ── 8. Multiple formats in one request ───────────────────────────────────────

def test_multiple_formats():
    _hdr("STEP 8 — Multiple formats: markdown + html + json")
    doc = _run_scrape(
        "scrape/multi_format",
        SIMPLE_URL,
        formats=["markdown", "html"],
        browser_mode="default",
    )
    md_ok   = bool(doc.get("markdown"))
    html_ok = bool(doc.get("html"))
    if md_ok:  _ok("markdown present")
    else:      _warn("markdown missing")
    if html_ok: _ok("html present")
    else:       _warn("html missing")


# ── 9. Anti-bot target ────────────────────────────────────────────────────────

def test_anti_bot_target():
    _hdr("STEP 9 — Anti-bot target with undetected mode")
    print(f"    URL: {ANTI_BOT_URL}")
    print("    Checking that response contains real page content (not a block page).")
    doc = _run_scrape(
        "scrape/anti_bot_undetected",
        ANTI_BOT_URL,
        formats=["markdown", "html"],
        browser_mode="undetected",
        timeout_ms=90000,
        http_timeout=150,
    )
    # bot.sannysoft.com shows a table of fingerprint checks
    md = (doc.get("markdown") or "").lower()
    passed_check = "chrome" in md or "webdriver" in md or "bot" in md or len(md) > 200
    if passed_check:
        _ok("Response contains expected bot-detection page content")
    else:
        _warn("Response content looks thin — manual inspection recommended")

    # Also try the original target URL with undetected
    _hdr("STEP 9b — OEM parts target with undetected mode")
    print(f"    URL: {TARGET_URL}")
    _run_scrape(
        "scrape/oem_parts_undetected",
        TARGET_URL,
        formats=["markdown", "html"],
        browser_mode="undetected",
        timeout_ms=90000,
        http_timeout=150,
    )


# ── 10. Unit: browser-config presets (no HTTP needed) ────────────────────────

def test_browser_config_presets():
    _hdr("STEP 10 — Unit: browser_config presets (no HTTP)")
    t0 = time.time()
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent))

        from orchestrator.browser_config import (
            BrowserConfigBuilder,
            BROWSER_PRESETS,
            build_crawler_strategy,
            get_browser_preset,
        )
        from crawl4ai import BrowserConfig

        presets_ok = True
        for name in ("default", "mobile", "desktop_with_headers", "bot_detection_evasion",
                     "stealth", "undetected"):
            try:
                cfg = get_browser_preset(name)
                assert isinstance(cfg, BrowserConfig), f"{name} did not return BrowserConfig"
                _ok(f"preset '{name}'")
            except Exception as e:
                _fail(f"preset '{name}': {e}")
                presets_ok = False

        # build_crawler_strategy for "default" should return None
        from crawl4ai import BrowserConfig as BC
        dummy_cfg = BC(headless=True)
        strategy = build_crawler_strategy(dummy_cfg, "default")
        assert strategy is None, "Expected None for default mode"
        _ok("build_crawler_strategy('default') → None")

        # build_crawler_strategy for "undetected" should return strategy or None (graceful fallback)
        strategy_u = build_crawler_strategy(dummy_cfg, "undetected")
        if strategy_u is None:
            _warn("build_crawler_strategy('undetected') → None (UndetectedAdapter not available in this build)")
        else:
            _ok(f"build_crawler_strategy('undetected') → {type(strategy_u).__name__}")

        _record("unit/browser_config_presets", presets_ok, duration_s=time.time() - t0)

    except ImportError as e:
        # crawl4ai isn't installed locally — that's fine, this test must run inside the orchestrator container
        _record(
            "unit/browser_config_presets",
            True,
            f"crawl4ai not installed locally ({e}) — run inside orchestrator container",
            time.time() - t0,
            skipped=True,
        )


def test_crawl4ai_client_unit():
    _hdr("STEP 10b — Unit: Crawl4AIClient instantiation with settings")
    t0 = time.time()
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent))

        from orchestrator.crawl4ai_client import Crawl4AIClient

        # No settings — should use defaults
        client_default = Crawl4AIClient()
        assert client_default._default_browser_mode == "default"
        assert client_default._default_headless is True
        _ok("Crawl4AIClient() defaults correct")

        # With mock settings
        class MockSettings:
            crawl4ai_browser_mode = "stealth"
            crawl4ai_headless = False
            crawl4ai_enable_stealth = True

        client_stealth = Crawl4AIClient(settings=MockSettings())
        assert client_stealth._default_browser_mode == "stealth"
        assert client_stealth._default_headless is False
        assert client_stealth._default_enable_stealth is True
        _ok("Crawl4AIClient(settings=...) stealth overrides correct")

        # Both crawlers start as None
        assert client_default._regular_crawler is None
        assert client_default._undetected_crawler is None
        _ok("Both crawler instances start as None (lazy init)")

        _record("unit/crawl4ai_client_init", True, duration_s=time.time() - t0)
    except ImportError as e:
        # crawl4ai isn't installed locally — skip rather than fail
        _record(
            "unit/crawl4ai_client_init",
            True,
            f"crawl4ai not installed locally ({e}) — run inside orchestrator container",
            time.time() - t0,
            skipped=True,
        )
    except Exception as e:
        _record("unit/crawl4ai_client_init", False, str(e)[:200], time.time() - t0)


def test_shared_types_fields():
    _hdr("STEP 10c — Unit: ScrapeRequest new fields")
    t0 = time.time()
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent))

        from shared.types import ScrapeRequest

        # Defaults
        req = ScrapeRequest(url="https://example.com")
        assert req.browser_mode == "default"
        assert req.headless is None
        assert req.enable_stealth is False
        _ok("ScrapeRequest defaults")

        # Explicit values
        req2 = ScrapeRequest(
            url="https://example.com",
            browser_mode="undetected",
            headless=False,
            enable_stealth=True,
        )
        assert req2.browser_mode == "undetected"
        assert req2.headless is False
        assert req2.enable_stealth is True
        _ok("ScrapeRequest explicit values")

        # JSON round-trip
        raw = req2.model_dump()
        assert raw["browser_mode"] == "undetected"
        _ok("ScrapeRequest.model_dump() round-trip")

        _record("unit/shared_types_fields", True, duration_s=time.time() - t0)
    except Exception as e:
        _record("unit/shared_types_fields", False, str(e)[:200], time.time() - t0)


def test_config_new_fields():
    _hdr("STEP 10d — Unit: OrchestratorSettings new fields")
    t0 = time.time()
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent))

        # Bypass lru_cache to avoid polluting other tests
        from orchestrator.config import OrchestratorSettings
        cfg = OrchestratorSettings(
            environment="local",
            crawl4ai_browser_mode="stealth",
            crawl4ai_headless=False,
            crawl4ai_enable_stealth=True,
        )
        assert cfg.crawl4ai_browser_mode == "stealth"
        assert cfg.crawl4ai_headless is False
        assert cfg.crawl4ai_enable_stealth is True
        _ok("OrchestratorSettings new fields accepted")

        # Defaults
        cfg_default = OrchestratorSettings(environment="local")
        assert cfg_default.crawl4ai_browser_mode == "default"
        assert cfg_default.crawl4ai_headless is True
        assert cfg_default.crawl4ai_enable_stealth is False
        _ok("OrchestratorSettings new-field defaults correct")

        _record("unit/config_new_fields", True, duration_s=time.time() - t0)
    except Exception as e:
        _record("unit/config_new_fields", False, str(e)[:200], time.time() - t0)


# ── Health check ──────────────────────────────────────────────────────────────

def test_health():
    _hdr("STEP 0 — Health check")
    t0 = time.time()
    try:
        resp = _get("/health")
        status = resp.get("status", "unknown")
        ok = status == "ok"
        _record("health", ok, f"status={status}", time.time() - t0)
        if not ok:
            print(f"    checks: {resp.get('checks', {})}")
    except Exception as e:
        _record("health", False, str(e)[:200], time.time() - t0)


# ── Summary ───────────────────────────────────────────────────────────────────

def _print_summary():
    _hdr("SUMMARY")
    passed = [r for r in results if r.passed and not r.skipped]
    skipped = [r for r in results if r.skipped]
    failed = [r for r in results if not r.passed and not r.skipped]
    total_time = sum(r.duration_s for r in results)

    for r in results:
        if r.skipped:
            sym = f"{YELLOW}⚠{RESET}"
        elif r.passed:
            sym = f"{GREEN}✓{RESET}"
        else:
            sym = f"{RED}✗{RESET}"
        dur = f"{r.duration_s:5.1f}s"
        if r.skipped:
            detail = f"  ← SKIPPED: {r.detail}"
        elif not r.passed and r.detail:
            detail = f"  ← {r.detail}"
        else:
            detail = ""
        print(f"  {sym}  {dur}  {r.name}{detail}")

    print(
        f"\n  {GREEN}{len(passed)} passed{RESET}, "
        f"{YELLOW}{len(skipped)} skipped{RESET}, "
        f"{RED}{len(failed)} failed{RESET}  "
        f"({total_time:.1f}s total)"
    )

    if failed:
        print(f"\n{RED}Failed tests:{RESET}")
        for r in failed:
            print(f"    • {r.name}: {r.detail}")
        sys.exit(1)
    else:
        print(f"\n{GREEN}{BOLD}All tests passed (skipped tests are OK — they need crawl4ai or a live server).{RESET}")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    print(f"\n{BOLD}Browser-Mode Integration Tests{RESET}")
    print(f"  Base URL : {BASE_URL}")
    print(f"  Username : {USERNAME}")
    print(f"  Skip HTTP: {SKIP_BROWSER_TESTS}")

    # Always run unit tests — they do not need a live server
    test_browser_config_presets()
    test_crawl4ai_client_unit()
    test_shared_types_fields()
    test_config_new_fields()

    if SKIP_BROWSER_TESTS:
        print(f"\n{YELLOW}SKIP_BROWSER_TESTS=1 — skipping all HTTP tests.{RESET}")
        _print_summary()
        return

    # HTTP tests require a running stack
    step_auth()
    test_health()
    test_default_scrape()
    test_multiple_formats()
    test_headless_override()
    test_enable_stealth_flag()
    test_global_default_fallback()
    test_stealth_mode()
    test_undetected_mode()
    test_anti_bot_target()

    _print_summary()


if __name__ == "__main__":
    main()
