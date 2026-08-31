# Endpoint Selection Guide: Which API to Use?

When crawling e-commerce sites, you have **three main endpoints**. This guide helps you choose the right one.

## Quick Decision Tree

```
┌─ What are you crawling?
│
├─ A SINGLE PAGE
│  └─ Use: POST /scrape
│
├─ ENTIRE SITE (follow all links)
│  └─ Use: POST /crawl
│
└─ ANY WEBSITE (auto-detect products, handle dropdowns)
   ├─ Has dropdown menus/filters?
   │  └─ Yes → Use: POST /api/discover (with interact_with_menus: true)
   │  └─ No → Use: POST /api/discover (faster)
   │
   ├─ Needs pagination navigation?
   │  └─ Yes → Use: POST /api/discover (with interact_with_pagination: true)
   │  └─ No → Use: POST /api/discover
   │
   └─ Massive site (5000+ products)?
      └─ Use: POST /api/discover + webhooks
```

---

## Detailed Comparison

### 1. POST /scrape — Single Page Extraction

**Use when:**
- You have ONE specific URL to extract data from
- You need to script browser interactions (clicks, scrolls, typing)
- You're extracting with a custom JSON schema

**Example:**
```bash
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/product/widget-123",
    "formats": ["json"],
    "schema": {
      "type": "object",
      "properties": {
        "name": {"type": "string"},
        "price": {"type": "number"},
        "sku": {"type": "string"}
      }
    },
    "actions": [
      {"type": "wait", "value": "networkidle"}
    ]
  }'
```

**Pros:**
- ✅ Instant response (no polling)
- ✅ Full control via browser actions
- ✅ Custom schema extraction

**Cons:**
- ❌ One URL at a time (not for batch)
- ❌ Manual action scripting needed
- ❌ No auto-detection of products

**Speed:** Instant (30-60 sec per page)

**Best for:**
- Single product pages
- Complex interactions needed
- Structured data extraction with custom schema

---

### 2. POST /crawl — Site-Wide Link Following

**Use when:**
- You know the site structure (URL patterns)
- You want to crawl linked pages across a domain
- You want to use glob patterns to filter URLs

**Example:**
```bash
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://example.com/products",
    "include_paths": ["/product/*", "/item/*"],
    "exclude_paths": ["/admin/*"],
    "max_pages": 500,
    "per_domain_delay_ms": 1000
  }'
```

**Pros:**
- ✅ Automatic link discovery (follows internal links)
- ✅ URL filtering with glob patterns
- ✅ Respects rate limits (per_domain_delay_ms)
- ✅ Resumable (resubmit same request to continue from last page)

**Cons:**
- ❌ Doesn't click dropdowns/menus
- ❌ Doesn't handle pagination buttons
- ❌ Requires URL pattern knowledge
- ❌ No structured extraction by default

**Speed:** Sequential (one page at a time)

**Best for:**
- Crawling sites with clean URL structures
- You know which paths to include/exclude
- High-volume static HTML sites

---

### 3. POST /api/discover — Universal Product Discovery

**Use when:**
- You want to crawl ANY website (works for 1000s of different sites)
- Site has dropdowns, menus, or category filters
- You want AUTO-DETECTED product pages
- You want auto-extracted fields (name, SKU, price, images, category)

**Example:**
```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://example.com",
    "max_products": 500,
    "interact_with_menus": true,
    "interact_with_pagination": false,
    "output_format": "json"
  }'
```

**Pros:**
- ✅ Works on ANY website (not site-specific)
- ✅ Auto-detects product pages (URL patterns + heuristics)
- ✅ Auto-extracts fields (name, SKU, price, description, images, category)
- ✅ Clicks dropdowns/menus automatically
- ✅ Handles pagination (if enabled)
- ✅ Parallel crawling (5+ concurrent pages)
- ✅ Webhooks for large jobs
- ✅ Multiple output formats (JSON, CSV, NDJSON)

**Cons:**
- ❌ Can't customize extraction schema
- ❌ Slower for known URL patterns (over-engineered)
- ❌ No fine-grained browser control

**Speed:** Parallel (5+ pages at once, ~100-200 products/min)

**Best for:**
- Unknown website structures
- Sites with dropdowns/menus
- Extracting product catalogs
- Large-scale crawling (5000+ products)
- One-off site exploration

---

## Comparison Table

| Feature | /scrape | /crawl | /discover |
|---------|---------|--------|-----------|
| **URLs** | Single | Multiple (linked) | Multiple (auto-detected) |
| **Speed** | Sequential | Sequential | Parallel |
| **Dropdown clicks** | Manual via actions | ❌ | ✅ Automatic |
| **Pagination handling** | Manual via actions | ❌ | ✅ Automatic |
| **Auto product detection** | ❌ | ❌ | ✅ |
| **Field extraction** | Custom schema | Generic | Auto (name, SKU, price, etc.) |
| **Output formats** | JSON/HTML/Markdown | Cached pages | JSON/CSV/NDJSON |
| **Polling required** | ❌ | ✅ | ✅ |
| **Works on any site** | ✅ | ❌ (needs URL patterns) | ✅ |
| **Rate limiting** | Per request | per_domain_delay_ms | per_page_delay_ms |
| **Webhooks** | ❌ | ❌ | ✅ |
| **Resume on failure** | N/A | ✅ | ✅ |

---

## Scenario Examples

### Scenario 1: Extract one product page with custom schema

```bash
# Use: POST /scrape
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: key" \
  -d '{
    "url": "https://dealer.com/vehicle/123",
    "formats": ["json"],
    "schema": {
      "properties": {
        "vin": {"type": "string"},
        "odometer": {"type": "integer"}
      }
    }
  }'
```

✅ **Right choice** — Single URL, custom schema, instant response.

---

### Scenario 2: Crawl a parts site you know well (clean URLs)

```bash
# Use: POST /crawl
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: key" \
  -d '{
    "seed_url": "https://auto-parts.com/inventory",
    "include_paths": ["/product/*"],
    "max_pages": 200
  }'
```

✅ **Right choice** — Known URL patterns, sequential crawling is fine, no dropdowns.

---

### Scenario 3: Crawl a new e-commerce site you've never seen

```bash
# Use: POST /api/discover
curl -X POST http://localhost:8001/api/discover \
  -d '{
    "seed_url": "https://unknown-ecommerce.com",
    "max_products": 1000,
    "interact_with_menus": true
  }'
```

✅ **Right choice** — Unknown structure, menus exist, auto-detection needed, parallel speed.

---

### Scenario 4: Click through complex dropdown menus, extract one section

```bash
# Use: POST /scrape with actions
curl -X POST http://localhost:8000/scrape \
  -H "X-API-Key: key" \
  -d '{
    "url": "https://complex-site.com/search",
    "actions": [
      {"type": "click", "selector": ".brand-filter"},
      {"type": "click", "selector": "li[data-brand=toyota]"},
      {"type": "wait", "value": "networkidle"},
      {"type": "scroll"},
      {"type": "wait", "value": "2000"}
    ],
    "formats": ["markdown"]
  }'
```

✅ **Right choice** — Specific interactions, single URL, no polling needed.

---

### Scenario 5: Crawl a massive catalog (5000+ products) with dropdowns

```bash
# Use: POST /api/discover with webhook
curl -X POST http://localhost:8001/api/discover \
  -d '{
    "seed_url": "https://massive-catalog.com",
    "max_products": 5000,
    "interact_with_menus": true,
    "max_concurrency": 5,
    "output_format": "ndjson",
    "webhook_url": "https://my-app.com/webhooks/done",
    "webhook_secret": "secret123"
  }'
```

✅ **Right choice** — Massive scale, auto-detection, parallel crawling, webhooks for async notification.

---

## Hybrid Approaches

### Pattern A: Discover products, then enrich each

```python
# 1. Discover products (get list)
products = discover_products("https://example.com", max_products=100)

# 2. For each product, scrape with custom schema
for p in products:
    details = scrape_url(
        p["url"],
        schema={"properties": {"warranty": {...}, "spec_sheet": {...}}}
    )
```

### Pattern B: Crawl for URLs, then scrape each with actions

```python
# 1. Crawl to get all product URLs
urls = crawl_site("https://example.com", include_paths=["/product/*"])

# 2. Scrape each URL with specific actions
for url in urls:
    content = scrape_url(
        url,
        actions=[
            {"type": "click", "selector": ".spec-button"},
            {"type": "wait", "value": "networkidle"}
        ]
    )
```

### Pattern C: Discover, cache, then batch-scrape

```python
# 1. Fast discovery (just get product URLs)
results = discover_products("https://example.com")

# 2. Batch scrape discovered URLs with custom schema
for product_url in results:
    detailed = scrape_url(product_url, schema=custom_schema)
```

---

## Decision Flowchart (Decision Tree)

```
START: What are you crawling?
│
├─ Single URL?
│  └─ YES → Use /scrape
│     └─ Need browser actions?
│        ├─ YES → Use actions field in /scrape
│        └─ NO → Simple /scrape
│
├─ Multiple linked pages (known URL patterns)?
│  └─ YES → Use /crawl
│     └─ Can you define include_paths?
│        ├─ YES → Use /crawl
│        └─ NO → Fall through to /discover
│
└─ Unknown site structure?
   └─ YES → Use /api/discover
      ├─ Has dropdowns/menus?
      │  └─ YES → interact_with_menus: true
      │  └─ NO → interact_with_menus: false
      │
      ├─ Has pagination?
      │  └─ YES → interact_with_pagination: true
      │  └─ NO → interact_with_pagination: false
      │
      └─ Large scale (5000+ products)?
         └─ YES → Use webhooks
         └─ NO → Use polling
```

---

## Performance Benchmarks

### /scrape
- **Latency:** 30-60 seconds per page
- **Throughput:** ~1 page/min
- **Use case:** Single pages, precise control

### /crawl
- **Latency:** 50-100ms per page (after initial page)
- **Throughput:** ~60 pages/min (with 1000ms delay)
- **Use case:** Known URL patterns, sequential crawling

### /api/discover
- **Latency:** 100-500ms per page (5 concurrent)
- **Throughput:** ~100-200 products/min (with dropdowns)
- **Use case:** Unknown sites, dropdowns, auto-detection

**Example: Crawling 1000 products**
- `/scrape`: 16+ hours (not practical)
- `/crawl`: 16-30 minutes
- `/discover`: 5-10 minutes

---

## Recommendation Matrix

| Site Type | URL Knowledge | Has Dropdowns | Recommendation | Reason |
|-----------|---|---|---|---|
| **Known e-commerce** | High | No | `/crawl` | Efficient sequential crawling |
| **Unknown e-commerce** | Low | Yes | `/api/discover` | Auto-detection + dropdown handling |
| **Single product page** | — | — | `/scrape` | No polling, instant response |
| **Complex SPA** | Medium | Yes | `/scrape` + actions | Full browser control |
| **Massive catalog** | Low | Yes | `/api/discover` + webhooks | Parallel + async notification |
| **Parts catalog** | High | No | `/crawl` | Clean URLs, no dropdowns |
| **Department store** | Low | Yes | `/api/discover` | Multiple categories, filters |

---

## Summary

- **Use `/scrape`** for single URLs with custom extraction or complex interactions
- **Use `/crawl`** when you know the site structure and can define URL patterns
- **Use `/api/discover`** for unknown sites, dropdowns, menus, or large-scale crawling

For most **real-world e-commerce crawling**, `/api/discover` is the best choice because it handles **any website structure automatically**.
