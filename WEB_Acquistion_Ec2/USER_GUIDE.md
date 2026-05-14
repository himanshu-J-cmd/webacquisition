# User Guide — Scraping Platform

## Contents

1. [Overview](#1-overview)
2. [Getting Started](#2-getting-started)
   - 2.1 Obtain an API Key
   - 2.2 Base URL
   - 2.3 Authentication
3. [Scraping a Single Page](#3-scraping-a-single-page)
4. [Crawling Multiple Pages](#4-crawling-multiple-pages)
5. [Browser Actions (SPA Pages)](#5-browser-actions-spa-pages)
6. [Authenticating to Target Sites](#6-authenticating-to-target-sites)
7. [LLM Enrichment](#7-llm-enrichment)
8. [Cache Control](#8-cache-control)
9. [Response Formats](#9-response-formats)
10. [Error Reference](#10-error-reference)
11. [Rate Limits & Quotas](#11-rate-limits--quotas)
12. [Python SDK Examples](#12-python-sdk-examples)
13. [Admin Operations](#13-admin-operations)
14. [Running Locally (POC Mode)](#14-running-locally-poc-mode)

---

## 1. Overview

The Scraping Platform extracts structured content from web pages and enriches it with AI. It handles:

- **Single-page scrapes** — HTML to markdown/JSON in one request
- **Multi-page crawls** — follow links across a domain, resumable on failure
- **SPA pages** — script clicks, scrolls, typing, and JavaScript evaluation before extracting
- **Site authentication** — log in once; tokens are refreshed transparently
- **LLM enrichment** — pass extracted content to any supported AI provider for analysis

All interaction happens through a single REST API. You never call Firecrawl or the browser service directly.

---

## 2. Getting Started

### 2.1 Obtain an API Key

Contact your platform operator to create an API key. Keys are created via the admin endpoint (see §13).

Each key has a **quota** (total allowed requests). Your operator sets the quota when creating the key. You can check your usage at any time (§13.3).

### 2.2 Base URL

| Environment | URL |
|---|---|
| Local (Docker Compose) | `http://localhost:8000` |
| AWS (from CDK output) | `http://ScrapingPlatform-prod-xxxx.elb.amazonaws.com` |

### 2.3 Authentication

Pass your API key in the `X-API-Key` header on every request.

```bash
curl http://localhost:8000/health \
  -H "X-API-Key: your-api-key-here"
```

Missing or invalid keys return `401 Unauthorized`.

---

## 3. Scraping a Single Page

**Endpoint:** `POST /scrape`

Fetches a URL and returns its content as markdown, HTML, and/or structured JSON.

### Minimal request

```bash
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.cars.example.com/listing/123"
  }'
```

### Full request body

```json
{
  "url": "https://www.cars.example.com/listing/123",
  "formats": ["markdown", "html", "json"],
  "schema": {
    "type": "object",
    "properties": {
      "make": {"type": "string"},
      "model": {"type": "string"},
      "year": {"type": "integer"},
      "price": {"type": "number"},
      "mileage": {"type": "integer"},
      "vin": {"type": "string"}
    }
  },
  "cache_mode": "normal",
  "timeout_ms": 30000
}
```

| Field | Type | Default | Description |
|---|---|---|---|
| `url` | string | required | Full URL to scrape |
| `formats` | array | `["markdown"]` | `"markdown"`, `"html"`, `"json"` |
| `schema` | object | null | JSON Schema for structured extraction |
| `cache_mode` | string | `"normal"` | See §8 |
| `timeout_ms` | integer | `30000` | Request timeout in milliseconds |

### Response

```json
{
  "status": "ok",
  "document": {
    "markdown": "# 2021 Toyota Camry\n\nPrice: $24,500\n...",
    "html": "<h1>2021 Toyota Camry</h1>...",
    "json_data": {
      "make": "Toyota",
      "model": "Camry",
      "year": 2021,
      "price": 24500,
      "mileage": 32000,
      "vin": "4T1BF1FK0MU123456"
    },
    "source_url": "https://www.cars.example.com/listing/123",
    "fetched_at": "2026-04-25T14:30:00Z",
    "cached": false,
    "cache_tier": null
  }
}
```

When served from cache, `cached` is `true` and `cache_tier` is `"L1"`.

---

## 4. Crawling Multiple Pages

**Endpoint:** `POST /crawl` (start) · `GET /crawl/{job_id}` (status) · `DELETE /crawl/{job_id}` (cancel)

Crawls an entire domain starting from a seed URL. Pages are fetched serially (one at a time) with a configurable delay. Each fetched page is stored in the L1 cache.

### Start a crawl

```bash
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.cars.example.com/inventory",
    "include_paths": ["/inventory/*", "/listing/*"],
    "exclude_paths": ["/admin/*", "/account/*"],
    "per_domain_delay_ms": 1500,
    "max_pages": 200,
    "cache_mode": "normal"
  }'
```

| Field | Type | Default | Description |
|---|---|---|---|
| `seed_url` | string | required | Starting URL |
| `include_paths` | array | null | Glob patterns to include |
| `exclude_paths` | array | null | Glob patterns to exclude |
| `per_domain_delay_ms` | integer | `1000` | Delay between requests (ms) |
| `max_pages` | integer | `100` | Hard page limit |
| `max_concurrency` | integer | `1` | Always 1 — serial crawl |
| `cache_mode` | string | `"normal"` | See §8 |

### Response (202 Accepted)

```json
{
  "status": "accepted",
  "job_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
}
```

### Poll crawl status

```bash
curl http://localhost:8000/crawl/f47ac10b-58cc-4372-a567-0e02b2c3d479 \
  -H "X-API-Key: your-key"
```

```json
{
  "job": {
    "job_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "seed_url": "https://www.cars.example.com/inventory",
    "status": "running",
    "total_pages": 147,
    "completed_pages": 43,
    "failed_pages": 0,
    "created_at": "2026-04-25T14:30:00Z",
    "updated_at": "2026-04-25T14:31:15Z",
    "error": null
  }
}
```

**Possible `status` values:**

| Status | Meaning |
|---|---|
| `pending` | Job queued, not yet started |
| `running` | Actively fetching pages |
| `completed` | All pages fetched |
| `blocked` | Halted — 429 detected from target site |
| `cancelled` | Cancelled by caller |

### Resuming a failed crawl

If a crawl fails or is blocked, resubmit the **same request** (same `seed_url` + parameters). The platform serves already-fetched pages from the L1 cache and only requests the remaining pages from the network.

```bash
# Re-submit the original crawl request
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.cars.example.com/inventory",
    "include_paths": ["/inventory/*", "/listing/*"],
    "per_domain_delay_ms": 1500,
    "max_pages": 200
  }'
```

Pages already in the L1 cache are served instantly. Only unfetched pages hit the network.

### Cancel a crawl

```bash
curl -X DELETE http://localhost:8000/crawl/f47ac10b-58cc-4372-a567-0e02b2c3d479 \
  -H "X-API-Key: your-key"
```

---

## 5. Browser Actions (SPA Pages)

Many modern automotive sites use JavaScript to render content. The `actions` field on a `/scrape` request lets you script browser behaviour before extracting.

### Available action types

| Type | What it does | Required fields |
|---|---|---|
| `click` | Click an element | `selector` |
| `scroll` | Scroll the page | `selector` (optional) or `x`/`y` |
| `type` | Type text into a field | `selector`, `value` |
| `wait` | Wait for element, state, or time | `selector` or `value` |
| `js_eval` | Evaluate JavaScript | `script` |
| `screenshot` | Capture page (returns base64) | — |

### Example: click a tab, wait for content, then extract

```json
{
  "url": "https://www.dealer.example.com/car/456",
  "formats": ["markdown", "json"],
  "schema": {
    "type": "object",
    "properties": {
      "features": {"type": "array", "items": {"type": "string"}},
      "price": {"type": "number"}
    }
  },
  "actions": [
    {
      "type": "click",
      "selector": "button[data-tab='features']",
      "timeout_ms": 5000
    },
    {
      "type": "wait",
      "selector": ".features-list",
      "timeout_ms": 8000
    },
    {
      "type": "scroll",
      "selector": ".features-list"
    }
  ]
}
```

### Example: load more results with infinite scroll

```json
{
  "url": "https://www.cars.example.com/search?make=toyota",
  "formats": ["markdown"],
  "actions": [
    {"type": "wait", "value": "networkidle"},
    {"type": "scroll"},
    {"type": "wait", "value": "1000"},
    {"type": "scroll"},
    {"type": "wait", "value": "1000"},
    {"type": "scroll"},
    {"type": "wait", "value": "networkidle"}
  ]
}
```

### Example: extract data via JavaScript

```json
{
  "url": "https://www.dealer.example.com/vehicle/789",
  "formats": ["json"],
  "actions": [
    {
      "type": "js_eval",
      "script": "JSON.stringify(window.__INITIAL_STATE__.vehicle)"
    }
  ]
}
```

The `js_eval` result is returned in the response `document.json_data` field.

### Session timeouts

Browser sessions expire after:
- **10 minutes** from creation (hard limit)
- **5 minutes** of inactivity

If you receive a `410 Session Expired` error, resubmit the full scrape request; a new session will be created automatically.

---

## 6. Authenticating to Target Sites

**Endpoint:** `POST /authenticate`

Call this before scraping a site that requires login. Tokens are cached and refreshed automatically during crawls.

```bash
curl -X POST http://localhost:8000/authenticate \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "site": "https://www.dealer.example.com",
    "credentials": {
      "username": "your-username",
      "password": "your-password"
    }
  }'
```

```json
{
  "status": "ok",
  "site": "https://www.dealer.example.com",
  "message": "Authentication successful"
}
```

After a successful `/authenticate` call, all subsequent `/scrape` and `/crawl` requests to that domain will use the cached session.

**Token refresh behaviour:**
- On a `401` or `403` mid-scrape, the platform automatically attempts one refresh
- After two consecutive failures, the platform stops retrying and returns an error — call `/authenticate` again with fresh credentials

---

## 7. LLM Enrichment

**Endpoint:** `POST /enrich`

Pass extracted content to any supported LLM provider for analysis, summarisation, or extraction.

### Supported providers

| `provider` value | Model examples |
|---|---|
| `anthropic` | `claude-sonnet-4-6`, `claude-opus-4-7` |
| `openai` | `gpt-4o`, `gpt-4o-mini` |
| `ollama` | `llama3.2`, `mistral` |
| `vllm` | Any model loaded in vLLM |
| `lmstudio` | Any model loaded in LM Studio |

### Request

```bash
curl -X POST http://localhost:8000/enrich \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "# 2021 Toyota Camry\n\nPrice: $24,500\nMileage: 32,000 miles...",
    "prompt": "Extract vehicle details as JSON with keys: make, model, year, price_usd, mileage_miles, condition",
    "provider": "anthropic",
    "model": "claude-sonnet-4-6",
    "version": "1",
    "cache_mode": "normal"
  }'
```

| Field | Type | Default | Description |
|---|---|---|---|
| `content` | string | required | Text to enrich (typically `document.markdown`) |
| `prompt` | string | required | Instruction for the LLM |
| `provider` | string | `"anthropic"` | LLM provider |
| `model` | string | required | Model name |
| `version` | string | `"1"` | Cache namespace for prompt versioning |
| `cache_mode` | string | `"normal"` | See §8 |

### Response

```json
{
  "result": "{\"make\": \"Toyota\", \"model\": \"Camry\", \"year\": 2021, \"price_usd\": 24500, \"mileage_miles\": 32000, \"condition\": \"good\"}",
  "provider": "anthropic",
  "model": "claude-sonnet-4-6",
  "cached": false
}
```

### Replaying across different models (L2 cache)

The L2 cache key includes `provider + model + version + sha256(prompt + content)`. To compare outputs from different models on the same content without re-scraping:

1. Scrape the page once (content is in L1 cache)
2. Call `/enrich` with `provider=anthropic` and `model=claude-sonnet-4-6`
3. Call `/enrich` again with `provider=openai` and `model=gpt-4o`

Each call hits a different L2 cache entry. The scrape result is never re-fetched.

To force a fresh LLM call (ignore cached response), use `"cache_mode": "skip_l2"`.

---

## 8. Cache Control

All endpoints accept a `cache_mode` field.

| Mode | L1 read | L1 write | L2 read | L2 write | External calls |
|---|---|---|---|---|---|
| `normal` (default) | ✓ | ✓ | ✓ | ✓ | Only on cache miss |
| `cache_only` | ✓ | — | ✓ | — | Never — fails on miss |
| `skip_l1` | — | — | ✓ | ✓ | Always fetches page |
| `skip_l2` | ✓ | ✓ | — | — | Always calls LLM |
| `skip_all` | — | — | — | — | Always fetches everything |

### When to use each mode

**`normal`** — Default. Use for all standard operations.

**`cache_only`** — Use when you want to replay cached data through a new LLM without touching any target site. Returns a clear error if the content is not cached.

```json
{
  "url": "https://www.cars.example.com/listing/123",
  "cache_mode": "cache_only"
}
```

If the URL is not in the L1 cache, you receive:
```json
{"status": "error", "code": 404, "detail": "Cache miss in cache_only mode for key: abc123..."}
```

**`skip_l1`** — Force a fresh fetch from the target site (e.g. checking for price changes).

**`skip_l2`** — Force a fresh LLM call (e.g. testing a new prompt version). Set a new `version` value instead of `skip_l2` if you want both old and new results cached.

**`skip_all`** — Full fresh fetch and fresh LLM call. Use sparingly.

---

## 9. Response Formats

### Formats field

Pass one or more of these strings in `formats`:

| Value | Returns |
|---|---|
| `"markdown"` | Clean markdown text in `document.markdown` |
| `"html"` | Full page HTML in `document.html` |
| `"json"` | Structured data per your `schema` in `document.json_data` |

All three can be requested simultaneously:
```json
"formats": ["markdown", "html", "json"]
```

### Extracting structured JSON without a schema

If you omit `schema`, `document.json_data` will still be populated if the page contains obvious structured data (tables, `<script type="application/ld+json">`, etc).

For reliable extraction, always provide a JSON Schema.

---

## 10. Error Reference

All errors follow this shape:

```json
{
  "status": "error",
  "code": 409,
  "detail": "Domain 'cars.example.com' locked by job f47ac10b-..."
}
```

| HTTP Code | Meaning | What to do |
|---|---|---|
| `401` | Missing or invalid API key | Check `X-API-Key` header |
| `404` | Job or resource not found | Check the job ID |
| `409` | Domain locked by another active job | Wait for the other job to finish, or contact your operator to release the lock |
| `410` | Browser session expired | Resubmit the full request |
| `430` | Quota exceeded or per-domain rate limit | Wait and retry, or request a quota increase |
| `504` | Orchestrator timeout | Increase `timeout_ms` or retry |
| `531` | Target site unavailable or blocking | The site returned 429 or is down. Wait before retrying — the platform applies a 5-minute cooldown automatically |
| `503` | Extraction service (Firecrawl) unavailable | Contact your platform operator |
| `502` | LLM provider error | Check the `detail` field for the upstream error message |

### 429 / 531 handling

When the egress proxy detects a `429` from a target site:
1. The platform converts it to `531` and returns it to you immediately
2. The target domain is blocked for **5 minutes** in the egress proxy
3. Any requests to that domain during the cooldown also return `531`
4. After 5 minutes, normal requests resume

Do **not** retry immediately on a `531`. Wait at least 5 minutes.

---

## 11. Rate Limits & Quotas

### API key quota

Every API key has a total request quota (set by your operator, default 10,000). Each request to `/scrape`, `/crawl`, `/authenticate`, or `/enrich` deducts one from your quota.

Cache hits also deduct from quota (the platform still did work). Cache-only requests that return a hit still count.

To check your remaining quota, contact your operator (§13.3).

### Per-domain rate limits

The egress proxy enforces per-domain rate limits configured by the operator. Default is 1 request/second with a burst of 3.

If you exceed the per-domain limit, you receive `430` with `"detail": "Per-domain rate limit exceeded for ..."`.

**Best practices:**
- Use `per_domain_delay_ms: 1500` (1.5 seconds) in crawl requests for well-behaved crawling
- Never set `max_concurrency > 1` — the platform enforces serial crawling per domain
- Authenticate before scraping authenticated sites; failed auth attempts still consume quota

---

## 12. Python SDK Examples

Install dependencies:

```bash
pip install httpx
```

### Scrape a listing page

```python
import httpx

BASE_URL = "http://localhost:8000"
API_KEY  = "your-api-key"

def scrape_listing(url: str) -> dict:
    with httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY}) as client:
        resp = client.post("/scrape", json={
            "url": url,
            "formats": ["markdown", "json"],
            "schema": {
                "type": "object",
                "properties": {
                    "make":     {"type": "string"},
                    "model":    {"type": "string"},
                    "year":     {"type": "integer"},
                    "price":    {"type": "number"},
                    "mileage":  {"type": "integer"},
                    "vin":      {"type": "string"},
                }
            }
        })
        resp.raise_for_status()
        return resp.json()["document"]

doc = scrape_listing("https://www.cars.example.com/listing/123")
print(doc["json_data"])  # {'make': 'Toyota', 'model': 'Camry', ...}
```

### Run a full crawl and collect results

```python
import httpx
import time

BASE_URL = "http://localhost:8000"
API_KEY  = "your-api-key"

def crawl_and_wait(seed_url: str, max_pages: int = 50) -> str:
    with httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY}) as client:
        # Start crawl
        resp = client.post("/crawl", json={
            "seed_url": seed_url,
            "include_paths": ["/inventory/*", "/listing/*"],
            "per_domain_delay_ms": 1500,
            "max_pages": max_pages,
        })
        resp.raise_for_status()
        job_id = resp.json()["job_id"]
        print(f"Crawl started: {job_id}")

        # Poll until done
        while True:
            time.sleep(5)
            status_resp = client.get(f"/crawl/{job_id}")
            job = status_resp.json()["job"]
            print(f"  {job['completed_pages']}/{job['total_pages']} pages — {job['status']}")

            if job["status"] in ("completed", "blocked", "cancelled"):
                if job["status"] == "blocked":
                    print(f"WARNING: {job['error']}")
                return job_id

job_id = crawl_and_wait("https://www.cars.example.com/inventory", max_pages=100)
```

### Enrich scraped content with an LLM

```python
import httpx

BASE_URL = "http://localhost:8000"
API_KEY  = "your-api-key"

def enrich(markdown: str, prompt: str, provider: str = "anthropic", model: str = "claude-sonnet-4-6") -> str:
    with httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY}) as client:
        resp = client.post("/enrich", json={
            "content": markdown,
            "prompt": prompt,
            "provider": provider,
            "model": model,
        })
        resp.raise_for_status()
        return resp.json()["result"]

# Scrape then enrich
doc = scrape_listing("https://www.cars.example.com/listing/456")
analysis = enrich(
    doc["markdown"],
    "Assess condition and market value. Return JSON with keys: condition_score (1-10), estimated_market_value_usd, notes."
)
print(analysis)
```

### Authenticate before scraping a protected site

```python
import httpx

BASE_URL = "http://localhost:8000"
API_KEY  = "your-api-key"

with httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY}) as client:
    # Authenticate once
    auth_resp = client.post("/authenticate", json={
        "site": "https://dealer.example.com",
        "credentials": {"username": "user@example.com", "password": "password123"}
    })
    auth_resp.raise_for_status()
    print("Authenticated:", auth_resp.json()["message"])

    # Now scrape protected pages
    for listing_id in ["1001", "1002", "1003"]:
        resp = client.post("/scrape", json={
            "url": f"https://dealer.example.com/vehicle/{listing_id}",
            "formats": ["markdown"]
        })
        if resp.status_code == 200:
            doc = resp.json()["document"]
            print(f"  Scraped {listing_id}: {len(doc['markdown'])} chars")
        elif resp.status_code == 531:
            print(f"  Rate limited — waiting 5 minutes")
            time.sleep(300)
            break
```

### Compare LLM providers on the same content (L2 cache)

```python
import httpx

BASE_URL = "http://localhost:8000"
API_KEY  = "your-api-key"

with httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY}) as client:
    # Scrape once — result is cached in L1
    doc = client.post("/scrape", json={
        "url": "https://www.cars.example.com/listing/789",
        "formats": ["markdown"],
        "cache_mode": "normal",
    }).json()["document"]

    prompt = "Extract: make, model, year, price, mileage as JSON"

    # Try three providers — each calls its own LLM, no re-scraping
    for provider, model in [
        ("anthropic", "claude-sonnet-4-6"),
        ("openai",    "gpt-4o-mini"),
        ("ollama",    "llama3.2"),
    ]:
        resp = client.post("/enrich", json={
            "content":  doc["markdown"],
            "prompt":   prompt,
            "provider": provider,
            "model":    model,
            "version":  "v1",
        })
        if resp.status_code == 200:
            result = resp.json()
            print(f"\n{provider}/{model} (cached={result['cached']}):")
            print(result["result"])
```

---

## 13. Admin Operations

Admin endpoints require an API key that is in the `ADMIN_API_KEYS` list (set by the platform operator).

### 13.1 Create an API key

```bash
curl -X POST "http://localhost:8000/admin/keys?quota=50000" \
  -H "X-API-Key: your-admin-key"
```

```json
{"api_key": "Xyz...abc", "quota": 50000}
```

Store this key securely — it is only shown once.

### 13.2 Revoke an API key

```bash
curl -X DELETE http://localhost:8000/admin/keys/Xyz...abc \
  -H "X-API-Key: your-admin-key"
```

Returns `204 No Content` on success.

### 13.3 Check key usage

```bash
curl http://localhost:8000/admin/keys/Xyz...abc/usage \
  -H "X-API-Key: your-admin-key"
```

```json
{
  "api_key": "Xyz...abc",
  "used": 1234,
  "limit": 50000,
  "remaining": 48766
}
```

### 13.4 Force-release a domain lock

If a job crashed without releasing its domain lock, you can release it manually:

```bash
curl -X POST http://localhost:8000/admin/locks/cars.example.com/release \
  -H "X-API-Key: your-admin-key"
```

Returns `204 No Content`. The domain is immediately available for new jobs.

---

## 14. Running Locally (POC Mode)

### Requirements

- Docker Desktop (Mac/Windows) or Docker Engine + Compose plugin (Linux)
- At least 8 GB RAM available to Docker
- An Anthropic or OpenAI API key (optional for scraping, required for `/enrich`)

### Start the stack

```bash
# Clone / open the project
cd "path/to/Agentic Web Acquisition"

# Copy and edit environment variables
cp .env.example .env
# Edit .env: set ANTHROPIC_API_KEY, OPENAI_API_KEY, ADMIN_API_KEY

# Start all services
make up
# or: docker compose up --build -d
```

First start takes 3–5 minutes to build images and pull Firecrawl.

### Seed your first API key

```bash
# Replace 'my-first-key' with any string you like
make create-admin-key ADMIN_API_KEY=my-first-key
```

### Verify everything is running

```bash
# Check all containers are healthy
docker compose ps

# Test the API
curl http://localhost:8000/health
# → {"status":"ok","service":"platform-api"}

# Run a test scrape
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: my-first-key" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com", "formats": ["markdown"]}'
```

### View logs

```bash
# All services
make logs

# Single service
docker compose logs -f orchestrator
docker compose logs -f egress-proxy
```

### Stop the stack

```bash
make down
# or: docker compose down
```

Data in Redis and the local `cache/` directory persists between restarts.

### Iterating on scrape jobs locally

You do not need to restart the stack to change scrape parameters. Just edit your request JSON and re-POST to `/scrape`. The platform re-evaluates selectors, actions, and schemas on every request.

To test with a clean cache (force fresh fetch):

```json
{
  "url": "https://example.com",
  "cache_mode": "skip_l1"
}
```

To replay cached content through a new prompt without re-fetching:

```json
{
  "url": "https://example.com",
  "cache_mode": "cache_only"
}
```

Then call `/enrich` with your updated prompt.
