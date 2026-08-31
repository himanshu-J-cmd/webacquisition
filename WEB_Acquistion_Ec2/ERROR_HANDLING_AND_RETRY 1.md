# Error Handling & Retry Mechanism

**Version:** 2.4  
**Last updated:** June 2026  
**Scope:** Platform API → Orchestrator → Browser Service / Crawl4AI / Egress Proxy

This document describes how the framework classifies failures, surfaces them to API clients, and where automatic retries exist (or deliberately do not).

---

## 1. Design principles

| Principle | Implementation |
|-----------|----------------|
| **Platform-native errors** | Clients never see Crawl4AI or Playwright types. All failures are normalized to `PlatformError` subclasses with stable HTTP status codes. |
| **Fail fast on target blocking** | Target `429` responses trigger an immediate **hard stop** (531) and a **5-minute domain cooldown** — no silent retries to the target. |
| **Retry infrastructure, not targets** | Automatic retries apply to **egress-proxy connectivity** and **webhook delivery**, not to arbitrary scrape failures or rate-limited domains. |
| **Session safety** | Browser/session failures return **410** or **503** with `session_lost: true` so clients can restart flows instead of retrying blindly. |
| **Crawl resilience** | Multi-page crawls **continue** after per-page failures except `TargetBlockedError` (531), which halts the entire job. |

---

## 2. Error response shape

All platform errors use a consistent JSON body:

```json
{
  "status": "error",
  "code": 503,
  "detail": "Human-readable message",
  "upstream_detail": "Optional raw upstream text (orchestrator only)",
  "proxy_url": "Optional proxy URL (egress failures)",
  "session_lost": true,
  "holder_job_id": "Optional — domain lock conflicts (409)",
  "limit": 10000,
  "used": 10001
}
```

**Sources:**
- `orchestrator/main.py` — `PlatformError` handler (includes `upstream_detail`, `proxy_url`, `session_lost`)
- `platform_api/main.py` — `PlatformError` handler (includes `holder_job_id`, quota fields)
- `platform_api/services/upstream_errors.py` — proxies orchestrator errors through to clients

---

## 3. Platform status codes

Defined in `shared/status_codes.py` and `shared/exceptions.py`.

| Code | Exception | Meaning | Client should retry? |
|------|-----------|---------|----------------------|
| **401** | `UnauthorizedError` | Missing/invalid API key or JWT | No — fix credentials |
| **403** | `HTTPException` | SSRF blocked, policy denied, permission denied | No — fix URL or permissions |
| **404** | `CacheMissError` / HTTP 404 | Job not found, cache-only miss | No |
| **409** | `DomainLockError` | Another crawl job holds the domain lock | Yes — after other job completes |
| **410** | `SessionExpiredError` | Browser `session_id` registry or live tab missing | Yes — **new session** + restart flow |
| **430** | `QuotaExceededError` / `RateLimitError` | API quota or egress per-domain token bucket | Yes — after delay / quota increase |
| **502** | `AuthRefreshError` | Site authentication failed | Maybe — once, with valid credentials |
| **503** | `FirecrawlUnavailableError` / `EgressProxyUnavailableError` | Crawl4AI down, proxy unreachable, browser crash | Yes — exponential backoff; check `session_lost` |
| **504** | `HTTPException` | Platform API → orchestrator timeout | Yes — increase `timeout_ms` |
| **531** | `TargetBlockedError` | Target returned 429 or is blocking | **No** — wait **≥ 5 minutes** (domain cooldown) |

---

## 4. Error classification pipeline

```mermaid
flowchart TD
    A[Client request] --> B[Platform API]
    B --> C{Auth / Quota}
    C -->|fail| D[401 / 430]
    C -->|ok| E[Orchestrator]
    E --> F{Policy / SSRF}
    F -->|fail| G[403]
    F -->|ok| H[Scrape / Crawl / Auth]
    H --> I[Crawl4AI / Browser Service]
    I --> J[Egress Proxy]
    J --> K[Target site]
    I --> L{Exception?}
    L -->|PlatformError| M[Pass through]
    L -->|other| N[map_upstream_error]
    N --> M
    M --> O[JSON error response]
```

### 4.1 `map_upstream_error()` — orchestrator normalizer

**File:** `orchestrator/services/status_mapper.py`

Maps uncaught exceptions from scrape/crawl paths into `PlatformError`:

| Input | Mapped to |
|-------|-----------|
| Already `PlatformError` | Unchanged |
| `httpx.TimeoutException` | `TargetBlockedError` (531) |
| `httpx.ConnectError` | `FirecrawlUnavailableError` (503) |
| Proxy connection markers (`ERR_PROXY_*`, etc.) | `EgressProxyUnavailableError` (503) |
| Browser/page closed markers | `FirecrawlUnavailableError` (503, `session_lost: true`) |
| `httpx.HTTPStatusError` 429 | `TargetBlockedError` (531) |
| `httpx.HTTPStatusError` 401/403 | `AuthRefreshError` (502) |
| `httpx.HTTPStatusError` ≥ 500 | `FirecrawlUnavailableError` (503) |
| Everything else | `TargetBlockedError` (531) |

**Browser lifecycle detection:** `orchestrator/services/browser_lifecycle.py` — distinguishes Playwright “target closed” errors from true target-site blocks.

### 4.2 Crawl4AI client internal errors

**File:** `orchestrator/crawl4ai_client.py`

Before `map_upstream_error` runs, `Crawl4AIClient` raises typed errors directly:

| Condition | Exception |
|-----------|-----------|
| Crawl4AI `result.success == false` (non-proxy) | `FirecrawlUnavailableError` |
| Proxy connection error during scrape | Retried via `_run_with_proxy_recovery` (see §5.1) |
| Browser closed + `session_id` present | `SessionExpiredError` (410) |
| Browser closed, no session | `FirecrawlUnavailableError` (503, `session_lost: true`) |
| `skip_navigation` but tab missing | `SessionExpiredError` (410) |

---

## 5. Automatic retry mechanisms

### 5.1 Egress proxy recovery (scrape / action scrapes)

**File:** `orchestrator/crawl4ai_client.py` → `_run_with_proxy_recovery()`

When egress proxy is configured, scrape operations are wrapped in a retry loop.

| Setting | Default | Env var |
|---------|---------|---------|
| Retry attempts | `2` | `EGRESS_PROXY_RETRY_ATTEMPTS` |
| Delay between attempts | `2.0s` × attempt number | `EGRESS_PROXY_RETRY_DELAY_SECONDS` |
| Proxy health probe timeout | `5.0s` | `EGRESS_PROXY_HEALTH_TIMEOUT_SECONDS` |
| Fallback proxy URL | optional | `EGRESS_PROXY_URL_FALLBACK` |

**Flow:**

```
attempt 1 → scrape
  └─ proxy connection error?
       ├─ kill session_id (if any)
       ├─ close crawler only if no other active ops
       ├─ sleep (delay × attempt)
       ├─ probe primary proxy, then fallback
       ├─ if down: poll up to delay×3 seconds
       └─ retry scrape
attempt N → still failing → EgressProxyUnavailableError (503, session_lost if session_id)
```

**What is retried:** Only errors matching `is_proxy_connection_error()` (`orchestrator/services/egress_proxy.py`).

**What is not retried:** Crawl4AI extraction failures, target HTTP errors, browser crashes (unless they manifest as proxy errors).

### 5.2 Webhook delivery retries

**File:** `orchestrator/services/webhook_handler.py`

| Setting | Default |
|---------|---------|
| `max_retries` | `5` |
| `timeout_seconds` | `30` |
| Backoff | Exponential: 1s, 2s, 4s, 8s, 16s |

Triggered on crawl completion or `crawl.blocked` events. Failed deliveries after all retries are written to a Redis DLQ (`webhook:dlq`).

### 5.3 Auth token refresh (single retry policy)

**File:** `orchestrator/services/retry.py` → `TokenRefreshService`

Tracks per-site auth failures in memory:

- First `401/403` → `handle_auth_failure()` returns `True` (one refresh allowed)
- Second failure → returns `False` (stop retrying)

Used by the authenticate flow; tokens are cached in Redis (`authtoken:{site}`).

### 5.4 HTTP retry decorator (available, not wired globally)

**File:** `orchestrator/services/retry.py` → `http_retry()`

Tenacity-based decorator for `httpx.TimeoutException` and `httpx.ConnectError`:

- Max attempts: `2` (configurable)
- Backoff: exponential 1–10 seconds

Defined for reuse but **not** applied to scrape or crawl HTTP calls by default.

### 5.5 Crawl job per-page behavior (not a retry loop)

**File:** `orchestrator/routers/crawl.py`

| Error type | Crawl behavior |
|------------|----------------|
| `TargetBlockedError` (531) | **Halt job** → status `blocked`, release domain lock, fire webhook |
| Other `PlatformError` | Increment `failed_pages`, **continue** frontier |
| Generic `Exception` | Increment `failed_pages`, **continue** frontier |
| SSRF / policy block | Skip page, continue |
| L1 cache hit | Skip fetch, still discover links (resume semantics) |

There is **no automatic re-fetch** of a failed page in the same job run.

### 5.6 Concurrency guard (failure prevention, not retry)

**File:** `orchestrator/crawl4ai_client.py` → `_scrape_guard()`

Semaphore + per-`session_id` locks prevent concurrent browser races that previously caused false 531 errors. This is **preventive**, not a retry mechanism.

---

## 6. Egress proxy error handling

**Files:** `egress_proxy/addon.py`, `egress_proxy/response_handler.py`

### 6.1 Per-domain rate limiting (430)

Token-bucket per domain (Redis-backed). Excess requests are rejected **before** reaching the target:

```
HTTP 430 — "Per-domain rate limit exceeded for {domain}"
```

Configured via `DOMAIN_RATE_LIMITS` (default ~1 rps, burst 3).

### 6.2 Target 429 → platform 531 (hard stop)

When any upstream response is `429`:

1. Redis key `domain_blocked:{domain}` set with **300s TTL** (5 minutes)
2. Response rewritten to **531** with `x-platform-status: target-blocked`
3. Subsequent requests to that domain during cooldown → immediate **531** (no outbound call)

```python
# egress_proxy/response_handler.py
redis_client.set(f"domain_blocked:{domain}", "1", ex=300)
flow.response.status_code = 531
```

### 6.3 Crawl integration

`orchestrator/routers/crawl.py` catches `TargetBlockedError`, sets `job.status = "blocked"`, releases the domain lock, and dispatches a `crawl.blocked` webhook.

---

## 7. Session error handling

Persistent scrape sessions use a **two-layer registry**:

| Layer | Storage | Purpose |
|-------|---------|---------|
| Metadata | Redis `scrape:session:{id}` | Survives orchestrator awareness; TTL `SCRAPE_SESSION_TTL_SECONDS` |
| Live tab | Crawl4AI `browser_manager.sessions` | In-process Playwright page |

**Validation on `skip_navigation` requests** (`orchestrator/routers/scrape.py`):

1. Redis registry must exist → else **410**
2. Live Crawl4AI tab must exist → else **410** with restart guidance

**Session cleanup triggers:**

| Event | Effect |
|-------|--------|
| `DELETE /scrape/sessions/{id}` | `kill_session()` + Redis delete |
| Proxy recovery failure | `kill_session()` for that `session_id`; `session_lost: true` in 503 |
| Browser closed mid-operation | **410** (with session) or **503** (`session_lost: true`) |
| Orchestrator restart | Redis may exist; live tab gone → **410** on next `skip_navigation` |

**Client retry rule:** Do not retry the same `session_id` after 410/503+`session_lost`. Create a new session and replay the full login/CAPTCHA flow.

---

## 8. Browser Service errors

**Files:** `browser_service/services/session_manager.py`, `browser_service/routers/*.py`

| Error | Code | Retry |
|-------|------|-------|
| `SessionExpiredError` | 410 | New session |
| `PlatformError` from actions (bad selector, etc.) | 400 | Fix request |
| Capacity exhausted (all sessions in use) | 410 (`capacity`) | Backoff and retry |

Sessions use `scoped_session()` / `use_page()` to prevent eviction while Playwright operations are in flight.

---

## 9. Platform API layer

### 9.1 Quota enforcement (430)

**File:** `platform_api/middleware/quota.py`

Increments quota on `/scrape`, `/crawl`, `/authenticate`, `/enrich`. Exceeded quota → **430** with `limit` and `used`.

### 9.2 Upstream proxying

**File:** `platform_api/routers/scrape.py` (and other routers)

| Orchestrator condition | Platform API behavior |
|----------------------|----------------------|
| HTTP error with JSON body | Pass status + parsed `detail` |
| Connect error | **503** "Orchestrator unreachable" |
| Timeout | **504** "Orchestrator timeout" |

---

## 10. Client retry guidance

```mermaid
flowchart TD
    R[Receive error] --> C{code?}
    C -->|531| W[Wait ≥ 5 min — domain cooldown]
    C -->|430| Q[Wait / reduce rate / quota increase]
    C -->|503| P{session_lost?}
    P -->|true| NS[New session_id + restart flow]
    P -->|false| B[Exponential backoff 2s→30s, max 3–5 tries]
    C -->|410| NS
    C -->|409| L[Wait for holder job or contact operator]
    C -->|502| A[Retry auth once with valid credentials]
    C -->|401/403/404| X[Do not retry — fix request]
```

### Recommended backoff (503 without session_lost)

```python
import time
import httpx

def scrape_with_backoff(client, payload, max_attempts=4):
    for attempt in range(max_attempts):
        resp = client.post("/scrape", json=payload)
        if resp.status_code == 200:
            return resp.json()
        body = resp.json()
        if body.get("code") == 503 and not body.get("session_lost"):
            time.sleep(min(30, 2 ** attempt))
            continue
        resp.raise_for_status()
    raise RuntimeError("Scrape failed after retries")
```

### Do not retry

- **531** — domain is in 5-minute egress cooldown
- **410** with `session_id` — start a new session
- **403** — policy/SSRF/permission issue
- **400** — malformed request or invalid actions

---

## 11. Configuration reference

| Variable | Service | Default | Purpose |
|----------|---------|---------|---------|
| `EGRESS_PROXY_RETRY_ATTEMPTS` | Orchestrator | `2` | Proxy scrape retries |
| `EGRESS_PROXY_RETRY_DELAY_SECONDS` | Orchestrator | `2.0` | Backoff between proxy retries |
| `EGRESS_PROXY_HEALTH_TIMEOUT_SECONDS` | Orchestrator | `5.0` | Proxy probe timeout |
| `EGRESS_PROXY_URL_FALLBACK` | Orchestrator | `""` | Secondary proxy |
| `SCRAPE_SESSION_TTL_SECONDS` | Orchestrator | `7200` | Redis session registry TTL |
| `CRAWL4AI_MAX_CONCURRENT_SCRAPES` | Orchestrator | `5` | Browser concurrency cap |
| `DOMAIN_RATE_LIMITS` | Egress Proxy | `{}` | Per-domain token bucket JSON |
| `MAX_SESSIONS` | Browser Service | `5` | Max Playwright contexts |
| `DEFAULT_QUOTA` | Platform API | `10000` | Per API key quota |

---

## 12. Key source files

| Area | File |
|------|------|
| Exception types | `shared/exceptions.py` |
| Status code enum | `shared/status_codes.py` |
| Upstream error mapper | `orchestrator/services/status_mapper.py` |
| Browser lifecycle detection | `orchestrator/services/browser_lifecycle.py` |
| Proxy recovery retry | `orchestrator/crawl4ai_client.py` |
| Proxy error detection | `orchestrator/services/egress_proxy.py` |
| HTTP / auth retry utilities | `orchestrator/services/retry.py` |
| Crawl hard-stop logic | `orchestrator/routers/crawl.py` |
| Scrape error path | `orchestrator/routers/scrape.py` |
| Webhook retries | `orchestrator/services/webhook_handler.py` |
| Egress 429 → 531 | `egress_proxy/response_handler.py`, `egress_proxy/addon.py` |
| Platform API errors | `platform_api/main.py`, `platform_api/services/upstream_errors.py` |
| Client-facing guide | `USER_GUIDE.md` §10–11 |

---

## 13. Related documentation

- [USER_GUIDE.md](USER_GUIDE.md) — API consumer error table and 429/531 cooldown rules
- [ARCHITECTURE_V2.md](ARCHITECTURE_V2.md) — service boundaries and request flows
- [AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md) — production sizing and monitoring
- [EGRESS_PROXY_ISSUE.md](EGRESS_PROXY_ISSUE.md) — egress proxy troubleshooting
