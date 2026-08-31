# Client Integration Guide: Dynamic Pause & Anti-Bot Sessions

**Product:** Web Acquisition Platform v2.4  
**Audience:** Developers building OEM / acquisition client scripts  
**Last updated:** June 2026

This guide explains how to integrate **framework-level acquisition pause** (HTTP **429**) and **anti-bot-aware browser sessions** in client-side scripts that call `POST /scrape`.

**Related docs:**

- **Adapting other OEMs (1:30am / 410 window + session owner lock):** `docs/OEM-Client-Adaptation-Guide.md`
- **Logs + identity (`domain`/`username` on CloudWatch & responses, crawl/discover job owner):** `docs/OEM-Logs-and-Identity-Adaptation-Guide.md`
- QA testing flows: `docs/Anti-Bot-Session-Testing-Guide.md`
- Platform error taxonomy: `ERROR_HANDLING_AND_RETRY 1.md`
- Reference implementation: `Kia_OEM/helpers/acquisition_pause.py`, `Kia_OEM/helpers/login.py`, `Kia_OEM/helpers/session_recovery.py`

---

## 1. Two different “429” concepts

| Source | HTTP code | Meaning | Client action |
|--------|-----------|---------|---------------|
| **Framework acquisition pause** | **429** | Mandatory rest after cumulative active scrape time on a `session_id` | **Sleep `retry_after_seconds`**, retry **same** `session_id` and payload |
| **Target site rate limit** (via egress proxy) | **531** | OEM/WAF/Cloudflare block; domain cooldown in Redis | **Do not** retry immediately — wait ≥ 5 min, admin release, **new session** |

Only framework pause responses include `acquisition_paused: true`. Treat any other error code using the table in [section 6](#6-error-handling-matrix).

---

## 2. Framework acquisition pause (dynamic 429)

### 2.1 What the server tracks

When a scrape request includes `session_id`, the orchestrator:

1. Accumulates **active scrape time** per session in Redis (`active_seconds` on `scrape:session:{id}`).
2. Before each scrape, checks whether `active_seconds >= acquisition_session_max_seconds`.
3. If a break is due, returns **HTTP 429** with a **random pause** between `acquisition_pause_min_seconds` and `acquisition_pause_max_seconds`.
4. While the pause window is open, subsequent scrapes on the same `session_id` return **429** with **remaining** time in `retry_after_seconds`.
5. After the client waits and retries, the server resets `active_seconds` and increments `acquisition_sessions_completed`.

Pause duration is **chosen server-side** (uniform random in the min–max range). Clients must read `retry_after_seconds` — do not hard-code sleep times.

### 2.2 Request fields (`ScrapeRequest`)

Include on every `POST /scrape` that uses a session (omit to use server defaults from env):

```json
{
  "session_id": "<uuid>",
  "acquisition_session_max_seconds": 3600,
  "acquisition_pause_min_seconds": 300,
  "acquisition_pause_max_seconds": 900
}
```

| Field | Default (env) | Purpose |
|-------|---------------|---------|
| `acquisition_session_max_seconds` | `3600` | Max cumulative active scrape seconds before mandatory rest. Set `0` to disable pause for that request. |
| `acquisition_pause_min_seconds` | `300` | Minimum rest duration (seconds). |
| `acquisition_pause_max_seconds` | `900` | Maximum rest duration (seconds). |

Server env mirrors these: `ACQUISITION_SESSION_MAX_SECONDS`, `ACQUISITION_PAUSE_MIN_SECONDS`, `ACQUISITION_PAUSE_MAX_SECONDS`.

### 2.3 Response shape (orchestrator)

```json
{
  "status": "error",
  "code": 429,
  "detail": "Acquisition session break required; retry after 487s",
  "acquisition_paused": true,
  "retry_after_seconds": 487.0,
  "session_id": "a1b2c3d4-...",
  "acquisition_sessions_completed": 2
}
```

HTTP header: `Retry-After: <seconds>` (platform-api forwards this).

### 2.4 Response shape (platform-api)

Platform-api wraps orchestrator errors under `detail`:

```json
{
  "detail": {
    "status": "error",
    "code": 429,
    "detail": "Acquisition session break required; retry after 487s",
    "acquisition_paused": true,
    "retry_after_seconds": 487.0,
    "session_id": "a1b2c3d4-...",
    "acquisition_sessions_completed": 2
  }
}
```

Client parsers should check **both** top-level and nested `detail` for `acquisition_paused` (see reference helper below).

### 2.5 Client integration pattern

**Rules:**

1. Wrap every `POST /scrape` (with `session_id`) in a pause-aware retry loop.
2. On **429** + `acquisition_paused`: `sleep(retry_after_seconds)` then **retry the identical payload** (same `session_id`).
3. Do **not** create a new session for acquisition pause.
4. Cap retry rounds (e.g. `max_pause_rounds=50`) to avoid infinite loops if misconfigured.

**Reference implementation** (`Kia_OEM/helpers/acquisition_pause.py`):

```python
def pause_info_from_response(resp) -> tuple[bool, float]:
  """Return (is_paused, retry_after_seconds)."""
  if resp.status_code != 429:
      return False, 0.0
  try:
      data = resp.json()
  except ValueError:
      return False, 0.0

  if isinstance(data, dict) and data.get("acquisition_paused"):
      return True, float(data.get("retry_after_seconds") or 0)

  detail = data.get("detail") if isinstance(data, dict) else None
  if isinstance(detail, dict) and detail.get("acquisition_paused"):
      return True, float(detail.get("retry_after_seconds") or 0)

  retry_after = resp.headers.get("Retry-After")
  if retry_after:
      return True, float(retry_after)
  return False, 0.0


def post_scrape_with_pause_retry(*, url, payload, headers, timeout, max_pause_rounds=50):
    for _ in range(max_pause_rounds):
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        paused, wait_s = pause_info_from_response(resp)
        if paused:
            time.sleep(max(1.0, wait_s))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("acquisition pause retries exhausted")
```

**Usage in a pipeline** (`Kia_OEM/helpers/login.py` → `_scrape`):

```python
data = post_scrape_with_pause_retry(
    url=f"{ORCH_HOST}/scrape",
    payload={
        "url": target_url,
        "session_id": sid,
        "skip_navigation": True,
        "formats": ["html"],
        "cache_mode": "skip_all",
        "timeout_ms": 180000,
        "acquisition_session_max_seconds": 3600,
        "acquisition_pause_min_seconds": 300,
        "acquisition_pause_max_seconds": 900,
        "actions": [...],
    },
    headers={"Authorization": f"Bearer {token}"},
    timeout=240,
)
```

### 2.6 Quick test (short pause for dev)

Force a pause quickly by tightening limits on a test session:

```json
{
  "url": "https://example.com/",
  "session_id": "<SESSION_ID>",
  "formats": ["html"],
  "cache_mode": "skip_all",
  "timeout_ms": 30000,
  "acquisition_session_max_seconds": 1,
  "acquisition_pause_min_seconds": 2,
  "acquisition_pause_max_seconds": 3
}
```

Run two scrapes back-to-back; the second should return **429**. See `scripts/test_pause_429.py`.

---

## 3. Anti-bot detection with browser sessions

### 3.1 Why sessions matter

OEM sites (Kia, BMW, etc.) require:

- A **persistent browser tab** across login, CAPTCHA, and data extraction.
- **Relaxed anti-bot checks during login** so Cloudflare/CAPTCHA can complete.
- **Full anti-bot enforcement after login** on data pages.

The framework implements this with `session_id`, `login_phase`, `interactive_exempt`, and `domain_blocked` in Redis.

### 3.2 Session lifecycle

```
POST /scrape/sessions          → reserve session_id + pool slot (url + username required; one live session per domain+username)
POST /scrape (phase 1)         → login / CAPTCHA (may navigate)
POST /scrape/sessions/{id}/authenticated  → login complete; anti-bot fully on
POST /scrape (phase 2)         → skip_navigation: true, actions on same tab
DELETE /scrape/sessions/{id}   → cleanup
```

| Phase | `skip_navigation` | `authenticated` (Redis) | Anti-bot behavior |
|-------|-------------------|-------------------------|-------------------|
| Login | `false` | `false` | `interactive_exempt:{domain}` set; WAF HTML allowed through egress |
| Post-login data | `true` | `true` | Full egress inspection; **531** + `domain_blocked:{domain}` on WAF/429 |
| Login scrape on already-blocked domain | `false` | `false` | Preflight **531** bypassed during login phase only |

### 3.3 Recommended scrape payload (OEM login)

**Phase 1 — load login page / CAPTCHA:**

```json
{
  "url": "https://kiatechinfo.snapon.com/",
  "session_id": "<SESSION_ID>",
  "browser_mode": "undetected",
  "headless": true,
  "formats": ["html"],
  "cache_mode": "skip_all",
  "timeout_ms": 180000,
  "export_cookies": true,
  "actions": [
    {"type": "wait", "timeout_ms": 5000},
    {"type": "js_eval", "script": "..."}
  ]
}
```

**Mark login complete (required before data scraping):**

```http
POST /scrape/sessions/<SESSION_ID>/authenticated
Authorization: Bearer <token>
```

**Phase 2 — same tab, no reload:**

```json
{
  "url": "https://kiatechinfo.snapon.com/",
  "session_id": "<SESSION_ID>",
  "skip_navigation": true,
  "browser_mode": "undetected",
  "formats": ["html"],
  "cache_mode": "skip_all",
  "timeout_ms": 180000,
  "actions": [
    {"type": "click", "selector": "#menu-item", "timeout_ms": 30000}
  ]
}
```

Always route phase 1 and phase 2 through `post_scrape_with_pause_retry` when using `session_id`.

### 3.4 Anti-bot block (531) — client handling

When egress proxy detects WAF HTML or upstream **429**, the client receives:

```json
{
  "status": "error",
  "code": 531,
  "detail": "Domain 'example.com' is blocked (anti-bot / rate-limit hard stop)"
}
```

**Client must:**

1. **Stop** retrying the same scrape immediately.
2. Optionally call `POST /admin/locks/<domain>/release` (admin JWT).
3. Wait for domain cooldown (≥ 5 minutes by default).
4. Create a **new** `session_id` and replay the **full** login flow.

Do **not** wrap 531 in the acquisition-pause retry loop.

```python
def is_domain_blocked_error(resp) -> bool:
    return resp.status_code == 531


def handle_scrape_response(resp):
    if resp.status_code == 531:
        raise DomainBlockedError(resp.json())
    paused, wait_s = pause_info_from_response(resp)
    if paused:
        return "pause", wait_s
    resp.raise_for_status()
    return "ok", resp.json()
```

---

## 4. Session loss (410 / 503) — client handling

| Code | Typical cause | Client action |
|------|---------------|---------------|
| **410** | Redis session gone or browser tab closed (`skip_navigation` without live tab) | New `session_id` + full login |
| **503** + `session_lost: true` | Browser crash, proxy reset killed session | New `session_id` + full login |

**Do not** retry the same `session_id` after `session_lost`.

Reference: `Kia_OEM/helpers/session_recovery.py` — wraps work in `SessionContext.call()` which catches session-lost errors, re-runs login, and optionally re-navigates.

```python
@dataclass
class SessionContext:
    hdrs: dict
    sid: str
    renavigate: Callable[[], None] | None = None

    def call(self, fn, *, label=""):
        while True:
            try:
                return fn()
            except Exception as exc:
                if not is_session_lost_error(exc):
                    raise
                if not self.refresh(label=label):
                    raise
```

`is_session_lost_error` should match HTTP **410**, **503** with session-lost messaging, and Playwright “browser closed” text in the body.

---

## 5. End-to-end client architecture

```text
┌─────────────────────────────────────────────────────────────┐
│  Your OEM script                                            │
├─────────────────────────────────────────────────────────────┤
│  1. get_jwt()                                               │
│  2. create_session()                                        │
│  3. login_phase()     → post_scrape_with_pause_retry        │
│  4. mark_authenticated()                                    │
│  5. work_loop():                                            │
│       post_scrape_with_pause_retry(skip_navigation=true)    │
│       on 531 → abort / admin release / new session          │
│       on 410/503 session_lost → SessionContext.refresh()    │
│  6. delete_session()                                        │
└─────────────────────────────────────────────────────────────┘
```

### 5.1 Minimal Python client skeleton

```python
import os
import time
import requests

ORCH_HOST = os.environ["ORCH_HOST"].rstrip("/")
AUTH = {
    "username": os.environ["ORCH_USERNAME"],
    "password": os.environ["ORCH_PASSWORD"],
}


def get_token() -> str:
    r = requests.post(f"{ORCH_HOST}/auth/token", json=AUTH, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def create_session(hdrs: dict) -> str:
    r = requests.post(
        f"{ORCH_HOST}/scrape/sessions",
        json={
            "url": TARGET_URL,
            "username": OEM_USERNAME,
            "browser_mode": "undetected",
            "headless": True,
        },
        headers=hdrs,
        timeout=180,
    )
    r.raise_for_status()
    return r.json()["session_id"]


def mark_authenticated(hdrs: dict, sid: str) -> None:
    r = requests.post(f"{ORCH_HOST}/scrape/sessions/{sid}/authenticated", headers=hdrs, timeout=30)
    r.raise_for_status()


def scrape(hdrs: dict, payload: dict, *, timeout: int = 240) -> dict:
    # Import or copy post_scrape_with_pause_retry from Kia_OEM/helpers/acquisition_pause.py
    from helpers.acquisition_pause import post_scrape_with_pause_retry

    return post_scrape_with_pause_retry(
        url=f"{ORCH_HOST}/scrape",
        payload=payload,
        headers=hdrs,
        timeout=timeout,
    )


def run_oem_job():
    token = get_token()
    hdrs = headers(token)
    sid = create_session(hdrs)

    try:
        # Phase 1: login
        scrape(hdrs, {
            "url": "https://example-oem.com/login",
            "session_id": sid,
            "browser_mode": "undetected",
            "formats": ["html"],
            "cache_mode": "skip_all",
            "timeout_ms": 180000,
            "actions": [{"type": "wait", "timeout_ms": 5000}],
        })

        mark_authenticated(hdrs, sid)

        # Phase 2: data extraction on same tab
        doc = scrape(hdrs, {
            "url": "https://example-oem.com/app",
            "session_id": sid,
            "skip_navigation": True,
            "browser_mode": "undetected",
            "formats": ["html"],
            "cache_mode": "skip_all",
            "timeout_ms": 120000,
            "actions": [{"type": "click", "selector": "#nav", "timeout_ms": 30000}],
        })
        return doc
    finally:
        requests.delete(f"{ORCH_HOST}/scrape/sessions/{sid}", headers=hdrs, timeout=60)
```

### 5.2 Environment variables (client `.env`)

```bash
ORCH_HOST=https://web-acquisition-api.dev.example.com
ORCH_USERNAME=admin
ORCH_PASSWORD=<from-secrets-manager>

# Optional per-OEM tuning (passed in scrape payload or env defaults)
ACQUISITION_SESSION_MAX_SECONDS=3600
ACQUISITION_PAUSE_MIN_SECONDS=300
ACQUISITION_PAUSE_MAX_SECONDS=900
```

Dev cloud uses **JWT only** (no `X-API-Key` required).

---

## 6. Error handling matrix

| HTTP | Field / signal | Retry same `session_id`? | Action |
|------|----------------|------------------------|--------|
| **200** | — | — | Success |
| **429** | `acquisition_paused: true` | **Yes** | `sleep(retry_after_seconds)` → retry same payload |
| **410** | session not found / tab gone | **No** | New session + full login |
| **503** | `session_lost: true` | **No** | New session + full login |
| **531** | domain blocked | **No** | Stop; admin release; wait; new session |
| **403** | policy / SSRF | **No** | Fix URL or permissions |
| **504** | gateway timeout | Maybe | Increase `timeout_ms` / client HTTP timeout |

---

## 7. Checklist for new OEM integrations

- [ ] All `POST /scrape` calls with `session_id` use `post_scrape_with_pause_retry`
- [ ] `acquisition_session_*` fields set explicitly or inherited from env defaults
- [ ] Login flow uses `browser_mode: "undetected"` where OEM requires it
- [ ] `POST .../authenticated` called after successful login
- [ ] Phase 2 uses `skip_navigation: true` (never reload login page unnecessarily)
- [ ] **531** handled separately from **429** acquisition pause
- [ ] **410** / **503 session_lost** trigger session refresh, not blind retry
- [ ] `DELETE /scrape/sessions/{id}` on script exit (`atexit` / `finally`)
- [ ] Client HTTP timeout ≥ scrape `timeout_ms` (plus buffer for pause sleeps)

---

## 8. File map (copy from Kia_OEM)

| Module | Responsibility |
|--------|----------------|
| `helpers/acquisition_pause.py` | Parse 429 pause; sleep; retry scrape |
| `helpers/login.py` | Session create, JWT, login phases, `_scrape` wrapper |
| `helpers/session_recovery.py` | `SessionContext` refresh on session loss |
| `helpers/session_tracker.py` | Track session IDs for cleanup on exit |
| `scripts/monitor_acquisition_redis.py` | Observe pause cycles in Redis (ops/debug) |

When starting a new OEM package, copy `acquisition_pause.py` into your project (or depend on `Kia_OEM/helpers` as a shared library) and wire every scrape through it.

---

*Scraping Platform - Web Acquisition Platform - Internal developer document*
