# Docs Interface Summary: Quick Reference

## The Three Ways to Use the Platform

### 1. **Swagger UI** (Interactive Docs) — Best for Testing
**URL:** `http://localhost:8001/docs`

- Click buttons, fill forms, get instant responses
- No coding required
- Perfect for learning and quick tests
- See results directly in browser

**Best for:**
- Learning how the API works
- One-off crawls
- Testing different parameters
- No code access needed

### 2. **Python Script** — Best for Automation
**File:** `QUICK_START_EXAMPLE.py`

```bash
python QUICK_START_EXAMPLE.py "https://your-site.com"
```

- Handles polling automatically
- Saves results to JSON
- Can integrate into pipelines
- Repeatable and scriptable

**Best for:**
- Repeating the same crawl
- Integration with other tools
- Batch processing
- Scheduled jobs

### 3. **cURL / REST Client** — Best for Integration
```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{"seed_url": "...", "max_products": 500}'
```

- Use with Postman, Insomnia, etc.
- Easy to integrate into any system
- Language-agnostic

**Best for:**
- Integration with external apps
- Webhook automation
- CI/CD pipelines
- REST client apps

---

## Quick Start: Use the Swagger UI

### 1. Open Docs
```
http://localhost:8001/docs
```

### 2. Start Discovery
- Click **discovery** section → expand
- Click **POST /api/discover** → blue button
- Click **[Try It Out]**
- Change `seed_url` to your site
- Click **[Execute]**
- **Copy the `job_id`**

### 3. Check Progress
- Click **GET /api/discover/{job_id}** → blue button
- Click **[Try It Out]**
- Paste the `job_id`
- Click **[Execute]**
- Repeat until `status: "completed"`

### 4. Get Results
- Click **GET /api/discover/{job_id}/results** → blue button
- Click **[Try It Out]**
- Paste the `job_id`
- Click **[Execute]**
- Copy JSON → Save as `products.json`

**That's it!** You now have extracted products.

---

## Endpoint Quick Reference

### Universal Discovery (Works on ANY Site)
```
POST /api/discover
```

**Best for:** Unknown sites, dropdowns, menus, large catalogs

**Parameters:**
- `seed_url`: Website to crawl
- `max_products`: How many to extract (default 500)
- `interact_with_menus`: Click dropdowns (default true)
- `interact_with_pagination`: Click "Next" buttons (default false)
- `output_format`: "json", "csv", or "ndjson"

**Returns:** `job_id` to poll

---

### Single URL Extraction
```
POST /api/scrape
```

**Best for:** One product page, custom schema

**Parameters:**
- `url`: Product URL
- `formats`: ["markdown", "json", "html"]
- `schema`: Custom JSON schema (optional)
- `actions`: Browser actions for clicks/scrolls (optional)

**Returns:** Extracted content immediately

---

### Site Crawling (Known URL Patterns)
```
POST /api/crawl
```

**Best for:** Known URL structure, follow links

**Parameters:**
- `seed_url`: Starting URL
- `include_paths`: URL patterns to crawl
- `exclude_paths`: URL patterns to skip
- `max_pages`: Limit

**Returns:** `job_id` to poll

---

### Check Job Status
```
GET /api/discover/{job_id}
GET /api/crawl/{job_id}
```

**Returns:** Current progress, status, product count

---

### Get Results
```
GET /api/discover/{job_id}/results
```

**Returns:** Array of extracted products

---

### Login to Site (Then Crawl)
```
POST /api/authenticate
```

**Parameters:**
- `site`: URL of site requiring login
- `credentials`: `{"username": "...", "password": "..."}`

**Returns:** Session cached for future requests

---

### Enrich Data with LLM
```
POST /api/enrich
```

**Parameters:**
- `document`: Extracted markdown
- `instruction`: What to extract
- `provider`: "anthropic", "openai", etc.
- `model`: Which model to use

**Returns:** LLM-extracted structured data

---

## Common Workflows

### Workflow 1: Quick Product Extraction (10 minutes)

1. Open `http://localhost:8001/docs`
2. POST /api/discover → Try It Out → Execute
3. Copy job_id
4. GET /api/discover/{job_id} → Wait for "completed"
5. GET /api/discover/{job_id}/results → Save JSON

**Result:** 500+ products extracted

---

### Workflow 2: Large-Scale Crawl (Async with Webhooks)

1. POST /api/discover with `webhook_url`
2. (Walk away, do other work)
3. Webhook fires when complete
4. Fetch results via API

**Result:** 5000+ products in background

---

### Workflow 3: Single Product with Custom Schema

1. POST /api/scrape → Try It Out
2. Enter URL and custom JSON schema
3. Execute
4. Get instant response

**Result:** Structured data per your schema

---

### Workflow 4: Extract + Enrich

1. POST /api/scrape (get markdown)
2. POST /api/enrich (process with LLM)
3. Get enriched structured data

**Result:** AI-extracted features, specs, etc.

---

## Parameter Quick Guide

### For Speed (Fast Crawling)
```json
{
  "max_concurrency": 5,
  "per_page_delay_ms": 200
}
```
**Result:** ~200 products/min (but may hit rate limits)

### For Stability (Respectful Rate Limiting)
```json
{
  "max_concurrency": 1,
  "per_page_delay_ms": 1000
}
```
**Result:** ~60 products/min (safe, unlikely to block)

### For Complex Sites (Dropdowns)
```json
{
  "interact_with_menus": true,
  "page_timeout_ms": 60000
}
```
**Result:** Clicks all menus, waits for content

### For Pagination
```json
{
  "interact_with_pagination": true
}
```
**Result:** Clicks "Next" buttons automatically

### For Large Sites (5000+)
```json
{
  "max_products": 5000,
  "max_concurrency": 5,
  "webhook_url": "https://your-app.com/webhook"
}
```
**Result:** Parallel crawl + async notification

---

## Browser Automation Actions

In `/api/scrape`, use `actions` array:

### Click
```json
{"type": "click", "selector": ".button"}
```

### Scroll
```json
{"type": "scroll", "selector": ".list"}
```

### Type
```json
{"type": "type", "selector": "#search", "value": "widget"}
```

### Wait for Element
```json
{"type": "wait", "selector": ".results"}
```

### Wait for Network Idle
```json
{"type": "wait", "value": "networkidle"}
```

### Wait for Time
```json
{"type": "wait", "value": "2000"}
```

### Execute JavaScript
```json
{"type": "js_eval", "script": "window.data"}
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| "429 Too Many Requests" | Increase `per_page_delay_ms` to 2000+, reduce `max_concurrency` to 1 |
| "Connection timeout" | Increase `page_timeout_ms` to 90000+ |
| Job taking too long | Normal for complex sites; use webhooks instead of polling |
| No products found | Set `interact_with_menus: true` if site has dropdowns |
| "Session expired" | Re-run `/authenticate` endpoint |
| Memory exhausted | Clear cache: `docker exec orchestrator redis-cli FLUSHDB` |

---

## Files to Read

| Document | Purpose |
|----------|---------|
| **START_HERE.md** | Entry point, quick start |
| **ENDPOINT_COMPARISON.md** | Which endpoint to use |
| **ECOMMERCE_CRAWLING_GUIDE.md** | Complete implementation guide |
| **SWAGGER_UI_TUTORIAL.md** | Detailed Swagger UI walkthrough |
| **DOCS_VISUAL_GUIDE.md** | Step-by-step with "click here" |
| **QUICK_START_EXAMPLE.py** | Working Python script |

---

## The 5-Minute Workflow

```
$ curl http://localhost:8001/docs
↓
Click POST /api/discover → [Try It Out] → [Execute]
↓
Copy job_id = "disc-abc123"
↓
Click GET /api/discover/disc-abc123 → [Try It Out] → [Execute]
↓
Wait for status: "completed"
↓
Click GET /api/discover/disc-abc123/results → [Try It Out] → [Execute]
↓
Save JSON response as products.json
✅ Done!
```

---

## Real Examples

### Example 1: Auto Parts Site
```json
{
  "seed_url": "https://www.autoparts-retailer.com",
  "max_products": 1000,
  "interact_with_menus": true
}
```

### Example 2: Electronics Retailer
```json
{
  "seed_url": "https://www.electronics-retailer.com",
  "max_products": 2000,
  "per_page_delay_ms": 500
}
```

### Example 3: Machinery Catalog
```json
{
  "seed_url": "https://www.machinery-supplier.com",
  "max_products": 500,
  "interact_with_menus": true,
  "interact_with_pagination": true,
  "page_timeout_ms": 90000
}
```

### Example 4: With Webhook Notification
```json
{
  "seed_url": "https://massive-catalog.com",
  "max_products": 5000,
  "webhook_url": "https://my-app.com/webhooks/done",
  "webhook_secret": "secret123"
}
```

---

## Architecture in One Picture

```
You
 ↓
Browser (http://localhost:8001/docs) — Swagger UI
 ↓
REST API (Orchestrator v2.1)
 ↓
Crawl4AI (Rendering + Extraction)
 ↓
Target Website

Results flow back as JSON ← You get extracted products
```

---

## Key Concepts

**Crawl4AI Containment**
- Only `orchestrator/crawl4ai_client.py` touches Crawl4AI
- All routers use platform-native types
- Easy to swap or update

**Job-Based Processing**
- POST endpoint returns `job_id`
- GET endpoint polls status
- Results cached automatically

**Three Output Formats**
- `json`: Array of objects
- `csv`: Spreadsheet format
- `ndjson`: One object per line (streaming)

**Rate Limiting**
- `per_page_delay_ms`: Delay between requests
- `max_concurrency`: Parallel threads
- Respect robots.txt and site terms

---

## You're Ready!

**Next step:** Open your browser and go to:

```
http://localhost:8001/docs
```

Then follow either:
1. **DOCS_VISUAL_GUIDE.md** — For step-by-step "click here" instructions
2. **SWAGGER_UI_TUTORIAL.md** — For detailed explanations
3. **START_HERE.md** → **ENDPOINT_COMPARISON.md** — For learning

**Good luck! 🚀**
