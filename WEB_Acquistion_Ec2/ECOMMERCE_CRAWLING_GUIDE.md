# Complete Guide: E-Commerce & Complex Site Crawling at Scale

This guide shows how to leverage the platform's architecture (built on Crawl4AI) to crawl any e-commerce or complex website with dynamic dropdowns, pagination, category browsing, and product extraction.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    Your Application                              │
│                   (Python/JavaScript/cURL)                       │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTP REST API
┌──────────────────────────────▼──────────────────────────────────┐
│              Scraping Platform Orchestrator (v2.1)               │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Routers: /scrape, /crawl, /discover, /enrich            │   │
│  │ Services: domain_lock, job_store, crawl_frontier        │   │
│  │ Cache: L1 (local/S3), L2 (S3/local)                     │   │
│  │ Webhooks: HMAC-SHA256 signed callbacks                  │   │
│  │ Monitoring: Real-time job tracking & metrics            │   │
│  └──────────────────────────────────────────────────────────┘   │
└──────────────────────────────┬──────────────────────────────────┘
                               │
              ┌────────────────┼────────────────┐
              │                │                │
    ┌─────────▼─────┐  ┌──────▼──────┐  ┌──────▼──────┐
    │  Crawl4AI     │  │   Redis     │  │  S3/Local   │
    │  (rendering & │  │  (state,    │  │  (cache)    │
    │   extraction) │  │  locks)     │  │             │
    └───────────────┘  └─────────────┘  └─────────────┘
```

## Core Concepts

### 1. Three Types of Crawling

| Type | Endpoint | Use Case | Speed |
|------|----------|----------|-------|
| **Single Page** | `POST /scrape` | One URL + schema extraction | Instant |
| **Site Crawl** | `POST /crawl` | Follow links across domain | Sequential |
| **Universal Discovery** | `POST /api/discover` | Auto-detect products on ANY site | Parallel (5+ concurrent) |

### 2. How to Handle Complex Sites

The platform supports three levels of complexity:

- **Level 1 (Static HTML):** Basic crawling with caching
- **Level 2 (JavaScript-rendered):** Click dropdowns, scroll, wait for content to load
- **Level 3 (Full automation):** Combined with multi-page crawling + webhooks

---

## Scenario 1: Simple E-Commerce Site (Static HTML)

**Example:** Basic parts catalog with clean URLs and static HTML

```bash
# Start a site-wide crawl
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.parts-catalog.com/inventory",
    "include_paths": ["/product/*", "/part/*"],
    "exclude_paths": ["/admin/*", "/cart/*"],
    "max_pages": 1000,
    "per_domain_delay_ms": 1000,
    "cache_mode": "normal"
  }'
```

**Response (202 Accepted):**
```json
{
  "status": "accepted",
  "job_id": "crawl-abc123"
}
```

**Poll for progress:**
```bash
curl http://localhost:8000/crawl/crawl-abc123 \
  -H "X-API-Key: your-key"
```

**Response:**
```json
{
  "job": {
    "job_id": "crawl-abc123",
    "status": "running",
    "total_pages": 542,
    "completed_pages": 124,
    "failed_pages": 0
  }
}
```

All pages are cached in L1. If crawl pauses/fails, resubmit the same request — it resumes from where it stopped.

---

## Scenario 2: Site with Dynamic Dropdowns & Menu Navigation

**Example:** Auto parts site with brand/category filters in dropdown menus

### Step 1: Discover All Categories via Menu Interaction

Use the **Universal Discovery endpoint** which auto-clicks dropdowns:

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.autoparts-retailer.com",
    "max_products": 2000,
    "interact_with_menus": true,
    "interact_with_pagination": false,
    "page_timeout_ms": 60000,
    "per_page_delay_ms": 500,
    "output_format": "json"
  }'
```

**What this does:**
1. Loads the seed URL
2. Finds all dropdown/accordion elements (`.dropdown`, `[role=menu]`, etc.)
3. Clicks each one to discover hidden category links
4. Crawls all discovered category pages
5. Auto-detects product pages using URL patterns (`/product/`, `/item/`, `/part/`, etc.)
6. Extracts structured fields: name, SKU, price, description, images, category

**Response (202 Accepted):**
```json
{
  "job_id": "disc-xyz789",
  "status": "queued",
  "message": "Discovery started"
}
```

### Step 2: Poll for Completion

```bash
curl http://localhost:8001/api/discover/disc-xyz789
```

**Response:**
```json
{
  "job_id": "disc-xyz789",
  "status": "completed",
  "seed_url": "https://www.autoparts-retailer.com",
  "products_found": 1847,
  "pages_crawled": 342,
  "total_images": 5621
}
```

### Step 3: Retrieve Results

```bash
curl http://localhost:8001/api/discover/disc-xyz789/results > products.json
```

**Output (JSON array):**
```json
{
  "format": "json",
  "count": 1847,
  "products": [
    {
      "url": "https://www.autoparts-retailer.com/product/alternator-001",
      "name": "Bosch Alternator Alt-500",
      "sku": "ALT-500-OEM",
      "price": "$189.99",
      "category": "Electrical > Alternators > Bosch",
      "description": "High-output alternator for late-model sedans...",
      "image_count": 4,
      "images": [
        "https://www.autoparts-retailer.com/img/alt-500-1.jpg",
        "https://www.autoparts-retailer.com/img/alt-500-2.jpg",
        "https://www.autoparts-retailer.com/img/alt-500-3.jpg",
        "https://www.autoparts-retailer.com/img/alt-500-4.jpg"
      ]
    },
    {
      "url": "https://www.autoparts-retailer.com/product/starter-motor-002",
      "name": "Denso Starter Motor STR-205",
      "sku": "STR-205-OEM",
      "price": "$249.99",
      "category": "Electrical > Starters > Denso",
      "description": "OEM-equivalent starter motor...",
      "image_count": 3,
      "images": [...]
    }
  ]
}
```

### Convert to Other Formats

**Get as CSV:**
```bash
# Re-run discovery with csv output
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.autoparts-retailer.com",
    "max_products": 2000,
    "interact_with_menus": true,
    "output_format": "csv"
  }'
```

**Get as NDJSON (streaming):**
```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.autoparts-retailer.com",
    "output_format": "ndjson"
  }' > products.ndjson
```

Each line is one product JSON object (useful for streaming large datasets).

---

## Scenario 3: Complex SPA with Infinite Scroll & Dynamic Filtering

**Example:** Modern e-commerce site with React/Vue frontend, AJAX-loaded results

### Approach: Browser Actions + Scraping

For a single page with complex interactions:

```bash
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.modern-ecommerce.com/search?category=electronics",
    "formats": ["markdown", "json"],
    "schema": {
      "type": "object",
      "properties": {
        "products": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "name": {"type": "string"},
              "price": {"type": "number"},
              "rating": {"type": "number"},
              "in_stock": {"type": "boolean"}
            }
          }
        }
      }
    },
    "actions": [
      {
        "type": "wait",
        "value": "networkidle",
        "timeout_ms": 10000
      },
      {
        "type": "scroll",
        "timeout_ms": 3000
      },
      {
        "type": "wait",
        "value": "1000"
      },
      {
        "type": "scroll",
        "timeout_ms": 3000
      },
      {
        "type": "wait",
        "value": "1000"
      },
      {
        "type": "scroll",
        "timeout_ms": 3000
      },
      {
        "type": "wait",
        "value": "networkidle",
        "timeout_ms": 10000
      }
    ]
  }'
```

**Available Action Types:**

| Type | Example | Description |
|------|---------|-------------|
| `click` | `{"type": "click", "selector": ".load-more-btn"}` | Click element |
| `scroll` | `{"type": "scroll", "selector": ".product-list"}` | Scroll to load more |
| `type` | `{"type": "type", "selector": "#search", "value": "widget"}` | Type text |
| `wait` | `{"type": "wait", "selector": ".product"}` | Wait for element to appear |
| `wait` (network) | `{"type": "wait", "value": "networkidle"}` | Wait for network to idle |
| `wait` (time) | `{"type": "wait", "value": "2000"}` | Wait 2 seconds |
| `js_eval` | `{"type": "js_eval", "script": "..."}` | Execute JavaScript |

**Response:**
```json
{
  "status": "ok",
  "document": {
    "markdown": "# Search Results\n\n...",
    "json_data": {
      "products": [
        {
          "name": "Wireless Headphones Pro",
          "price": 129.99,
          "rating": 4.8,
          "in_stock": true
        },
        ...
      ]
    }
  }
}
```

---

## Scenario 4: Multi-Page Crawl with Pagination Navigation

**Example:** E-commerce site with "Next" buttons or numbered pagination

### Automatic Pagination via Discovery

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.electronics-store.com/products",
    "max_products": 5000,
    "interact_with_pagination": true,
    "max_concurrency": 3,
    "per_page_delay_ms": 1000,
    "output_format": "json"
  }'
```

**What happens:**
1. Loads seed URL
2. Auto-detects pagination controls (Next button, page links, etc.)
3. Clicks through pages, extracting products from each
4. Continues until `max_products` reached or no more pages

---

## Scenario 5: Authenticated Crawling (Login-Required Sites)

**Example:** Dealer portal or wholesale site requiring login

### Step 1: Authenticate

```bash
curl -X POST http://localhost:8000/authenticate \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "site": "https://wholesale.dealer-portal.com",
    "credentials": {
      "username": "dealer-username",
      "password": "dealer-password"
    },
    "actions": [
      {
        "type": "type",
        "selector": "#email",
        "value": "dealer-username"
      },
      {
        "type": "type",
        "selector": "#password",
        "value": "dealer-password"
      },
      {
        "type": "click",
        "selector": "button[type=submit]"
      },
      {
        "type": "wait",
        "selector": ".dashboard",
        "timeout_ms": 10000
      }
    ]
  }'
```

**Response:**
```json
{
  "status": "ok",
  "site": "https://wholesale.dealer-portal.com",
  "message": "Authentication successful"
}
```

### Step 2: Crawl with Authenticated Session

All subsequent `/scrape` and `/crawl` requests to this domain automatically use the cached session:

```bash
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://wholesale.dealer-portal.com/inventory",
    "max_pages": 500
  }'
```

The platform **automatically refreshes tokens** if they expire mid-crawl.

---

## Scenario 6: Large-Scale Crawl with Webhooks (5000+ Products)

**Example:** Crawling a massive catalog with ~5000+ products

### Submit with Webhook Notification

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://massive-catalog.com",
    "max_products": 5000,
    "interact_with_menus": true,
    "interact_with_pagination": true,
    "per_page_delay_ms": 500,
    "output_format": "json",
    "webhook_url": "https://my-app.com/webhooks/crawl-complete",
    "webhook_secret": "my-webhook-secret"
  }'
```

### Your Webhook Receives:

```json
{
  "event": "discovery.completed",
  "job_id": "disc-massive-001",
  "products_found": 4987,
  "pages_crawled": 892,
  "total_images": 23451,
  "result_url": "http://localhost:8001/api/discover/disc-massive-001/results",
  "timestamp": "2026-05-15T14:32:00Z"
}
```

Then fetch results asynchronously:

```bash
curl http://localhost:8001/api/discover/disc-massive-001/results > catalog.json
```

---

## Scenario 7: Intelligent Data Enrichment with LLM

**Example:** Extract structured data from unstructured product descriptions

### Step 1: Scrape Raw Content

```bash
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://automotive-parts.com/product/engine-block-sb",
    "formats": ["markdown"]
  }'
```

### Step 2: Enrich with LLM

```bash
curl -X POST http://localhost:8000/enrich \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "document": {
      "markdown": "# Engine Block SB...\n\n..."
    },
    "instruction": "Extract the following from this product description: dimensions, weight, material, compatible vehicles, warranty terms. Return as JSON.",
    "provider": "anthropic",
    "model": "claude-opus-4-7"
  }'
```

**Response:**
```json
{
  "status": "ok",
  "result": {
    "dimensions": "12\" x 8\" x 10\"",
    "weight": "45 lbs",
    "material": "Cast iron",
    "compatible_vehicles": ["Toyota Pickup 1985-1995", "4Runner 1986-1995"],
    "warranty_terms": "Lifetime warranty on manufacturing defects"
  }
}
```

---

## Python SDK Example: End-to-End Workflow

```python
import requests
import json
import time
from typing import Optional

class ScrapingPlatformClient:
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url
        self.api_key = api_key
        self.headers = {
            "X-API-Key": api_key,
            "Content-Type": "application/json"
        }
    
    def discover_products(
        self,
        seed_url: str,
        max_products: int = 2000,
        interact_with_menus: bool = True,
        interact_with_pagination: bool = False,
        webhook_url: Optional[str] = None
    ) -> str:
        """Start product discovery job. Returns job_id."""
        payload = {
            "seed_url": seed_url,
            "max_products": max_products,
            "interact_with_menus": interact_with_menus,
            "interact_with_pagination": interact_with_pagination,
            "output_format": "json",
        }
        if webhook_url:
            payload["webhook_url"] = webhook_url
            payload["webhook_secret"] = "my-secret"
        
        resp = requests.post(
            f"{self.base_url}/api/discover",
            headers=self.headers,
            json=payload
        )
        resp.raise_for_status()
        return resp.json()["job_id"]
    
    def get_discovery_status(self, job_id: str) -> dict:
        """Poll discovery job status."""
        resp = requests.get(
            f"{self.base_url}/api/discover/{job_id}",
            headers=self.headers
        )
        resp.raise_for_status()
        return resp.json()
    
    def get_discovery_results(self, job_id: str) -> list[dict]:
        """Retrieve discovered products."""
        resp = requests.get(
            f"{self.base_url}/api/discover/{job_id}/results",
            headers=self.headers
        )
        resp.raise_for_status()
        return resp.json()["products"]
    
    def wait_for_discovery(self, job_id: str, poll_interval: int = 5) -> list[dict]:
        """Wait for discovery to complete and return results."""
        while True:
            status = self.get_discovery_status(job_id)
            print(f"[{job_id}] Status: {status['status']}")
            
            if status["status"] == "completed":
                return self.get_discovery_results(job_id)
            elif status["status"] == "failed":
                raise Exception(f"Discovery failed: {status.get('error')}")
            
            time.sleep(poll_interval)
    
    def scrape_with_actions(
        self,
        url: str,
        actions: list[dict],
        formats: list[str] = ["markdown", "json"]
    ) -> dict:
        """Scrape URL with browser actions."""
        payload = {
            "url": url,
            "formats": formats,
            "actions": actions
        }
        resp = requests.post(
            f"{self.base_url}/scrape",
            headers=self.headers,
            json=payload
        )
        resp.raise_for_status()
        return resp.json()["document"]
    
    def enrich(
        self,
        markdown: str,
        instruction: str,
        provider: str = "anthropic",
        model: str = "claude-opus-4-7"
    ) -> dict:
        """Enrich content with LLM."""
        payload = {
            "document": {"markdown": markdown},
            "instruction": instruction,
            "provider": provider,
            "model": model
        }
        resp = requests.post(
            f"{self.base_url}/enrich",
            headers=self.headers,
            json=payload
        )
        resp.raise_for_status()
        return resp.json()["result"]


# Usage Example
if __name__ == "__main__":
    client = ScrapingPlatformClient(
        base_url="http://localhost:8000",
        api_key="your-api-key"
    )
    
    # 1. Discover products from e-commerce site
    print("🔍 Starting product discovery...")
    job_id = client.discover_products(
        seed_url="https://www.autoparts-retailer.com",
        max_products=1000,
        interact_with_menus=True,
        interact_with_pagination=False
    )
    print(f"Job ID: {job_id}")
    
    # 2. Wait for completion
    print("⏳ Waiting for discovery to complete...")
    products = client.wait_for_discovery(job_id)
    print(f"✅ Found {len(products)} products")
    
    # 3. Save results
    with open("products.json", "w") as f:
        json.dump(products, f, indent=2)
    
    # 4. Enrich first product with LLM
    if products:
        print("\n🤖 Enriching first product with LLM...")
        first_product = products[0]
        result = client.enrich(
            markdown=f"Product: {first_product['name']}\nSKU: {first_product['sku']}\nDescription: {first_product['description']}",
            instruction="Extract: dimensions, weight, compatible vehicles as JSON."
        )
        print("Enriched data:", json.dumps(result, indent=2))
```

---

## Performance Optimization Tips

### 1. Concurrent Discovery (Parallel Crawling)

```json
{
  "seed_url": "https://large-site.com",
  "max_concurrency": 5,
  "interact_with_menus": true
}
```

**Concurrency levels:**
- `1`: Serial crawling (safe, slowest)
- `3-5`: Moderate parallelism (recommended for most sites)
- `10+`: Aggressive (risk of blocks; use with `per_page_delay_ms: 2000+`)

### 2. Rate Limiting

```json
{
  "seed_url": "https://rate-limited-site.com",
  "per_page_delay_ms": 2000,
  "max_concurrency": 1
}
```

**Guidelines:**
- Conservative site: `per_page_delay_ms: 2000`, `max_concurrency: 1`
- Modern CDN-backed site: `per_page_delay_ms: 500`, `max_concurrency: 5`
- High-capacity site: `per_page_delay_ms: 200`, `max_concurrency: 10`

### 3. Cache Strategy

Results are automatically cached in L1 (local) and L2 (S3). Re-running the same `seed_url` reuses cache:

```bash
# First run (cache miss, ~10 min)
curl -X POST http://localhost:8001/api/discover \
  -d '{"seed_url": "...", "max_products": 1000}'

# Second run (cache hit, ~10 sec)
curl -X POST http://localhost:8001/api/discover \
  -d '{"seed_url": "...", "max_products": 1000}'
```

### 4. Timeout Configuration

```json
{
  "seed_url": "https://slow-site.com",
  "page_timeout_ms": 120000,
  "interact_with_menus": true
}
```

**Timeout values:**
- Static sites: `30000` (30 sec)
- JavaScript-heavy: `60000` (60 sec)
- Complex SPAs: `120000` (120 sec)

---

## Monitoring & Debugging

### Check Platform Health

```bash
curl http://localhost:8000/health \
  -H "X-API-Key: your-key"
```

### View Live Metrics

```bash
curl http://localhost:8000/api/monitor/health \
  -H "X-API-Key: your-key"
```

**Response:**
```json
{
  "active_jobs": 3,
  "cached_pages": 1847,
  "cache_size_gb": 2.3,
  "uptime_minutes": 1234,
  "last_error": null
}
```

### Access Dashboard

Open browser to: `http://localhost:8000/dashboard/`

Real-time view of:
- Active crawl jobs
- Cache performance
- Error logs
- Network traffic

---

## Common Errors & Solutions

| Error | Cause | Solution |
|-------|-------|----------|
| `429 Too Many Requests` | Rate limiting | Increase `per_page_delay_ms` or reduce `max_concurrency` |
| `Connection timeout` | Site slow/unreachable | Increase `page_timeout_ms` |
| `Session expired` | Auth token invalid | Call `/authenticate` again |
| `No products found` | Site structure unrecognized | Check URL patterns match `interact_with_menus` |
| `Memory exhausted` | Cache too large | Clear L2 cache or reduce `max_products` |

---

## Architecture Deep Dive

The platform enforces **strict separation of concerns**:

1. **Crawl4AI Containment** — Only `orchestrator/crawl4ai_client.py` imports Crawl4AI
2. **Platform Native Types** — Routers work with `ScrapeRequest` and `ExtractedDocument`, not Crawl4AI types
3. **Centralized Logging** — All modules use `slog.get_logger()` for unified observability
4. **Single Responsibility** — Each router handles one concern (scrape, crawl, discover, enrich, monitor)
5. **Cache Strategy** — L1 (hot, local) + L2 (cold, S3) with transparent fallback

This architecture ensures:
- ✅ Easy to extend (add new routers without touching Crawl4AI)
- ✅ Easy to test (mock platform types, not Crawl4AI)
- ✅ Easy to replace Crawl4AI (only update one module)
- ✅ Easy to scale (routers are stateless; Redis + S3 are the state)

---

## Next Steps

1. **Start simple:** Use `/api/discover` with a single URL
2. **Test menu interaction:** Add `"interact_with_menus": true`
3. **Scale up:** Increase `max_concurrency` and `max_products`
4. **Monitor:** Watch `/api/monitor/health` and the dashboard
5. **Enrich:** Pipe results to LLM for post-processing
6. **Automate:** Set up webhooks for large jobs

Good luck! 🚀
