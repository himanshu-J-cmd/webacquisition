# START HERE: How to Use the Platform for E-Commerce Crawling

This is your **entry point**. Read this first, then follow the links below.

## What This Platform Does

You can crawl **any website** to extract product data at scale:
- ✅ Auto-detect products on ANY site
- ✅ Handle dropdown menus and category filters automatically
- ✅ Extract structured data (name, SKU, price, images, descriptions, categories)
- ✅ Crawl 5000+ products in parallel (not sequential)
- ✅ Get results in JSON, CSV, or NDJSON format
- ✅ Subscribe to webhooks for job completion notifications

## Architecture

The platform is built on **Crawl4AI** with these layers:

```
Your Application (Python, JavaScript, cURL, Postman)
         ↓
REST API (v2.4 with webhooks, streaming, KMS, monitoring, and security hardening)
         ↓
Crawl4AI (rendering, JavaScript execution, content extraction)
         ↓
Redis (job state, domain locking, caching)
         ↓
Local/S3 Cache (L1 hot, L2 cold)
```

## Three Ways to Crawl

| Method | Best For | Speed |
|--------|----------|-------|
| **POST /scrape** | Single URL extraction | Instant |
| **POST /crawl** | Site crawling with known URL patterns | Sequential |
| **POST /api/discover** | Universal product detection (ANY site) | Parallel |

## Quick Start (5 minutes)

### 1. Start the Platform

```bash
cd "Agentic Web Acquisition"
docker-compose up -d
```

Check health:
```bash
curl http://localhost:8000/health
```

Response:
```json
{"status": "ok", "service": "orchestrator", "version": "2.4.0"}
```

Get a JWT before calling protected endpoints:

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"operator","password":"password"}' | jq -r '.access_token')
```

In v2.4, public extraction routes require `Authorization: Bearer $TOKEN`.

### 2. Run the Python Example

```bash
# Use default target (partshotlines.com)
python QUICK_START_EXAMPLE.py

# Or crawl your own URL
python QUICK_START_EXAMPLE.py "https://your-target.com"
```

The script will:
1. Start a discovery job
2. Poll every 15 seconds for progress
3. Save results to `products_{job_id}.json`
4. Show a summary

### 3. Check the Dashboard

Open browser to: **http://localhost:8000/dashboard/**

View real-time:
- Active crawl jobs
- Cache performance
- Metrics

## Comprehensive Guides

Choose based on your needs:

### For Learning the Basics
→ Read [ENDPOINT_COMPARISON.md](./ENDPOINT_COMPARISON.md)

**Summary:**
- What each endpoint does
- When to use each one
- Examples for different scenarios

### For Complete Implementation
→ Read [ECOMMERCE_CRAWLING_GUIDE.md](./ECOMMERCE_CRAWLING_GUIDE.md)

**Contents:**
- 7 detailed scenarios (simple HTML → complex SPA)
- Browser actions for dropdown clicks, scrolling, waiting
- Authentication for login-required sites
- LLM enrichment for post-processing
- Python SDK examples
- Performance optimization
- Monitoring & debugging
- Error troubleshooting

### For API Details
→ Read [USER_GUIDE.md](./USER_GUIDE.md)

**Contents:**
- Full endpoint documentation
- Request/response examples
- Cache control options
- Rate limiting guidelines
- Error reference

### For Discovery Endpoint
→ Read [DISCOVERY_ENDPOINT.md](./DISCOVERY_ENDPOINT.md)

**Contains:**
- `/api/discover` detailed reference
- Universal product detection patterns
- Field extraction heuristics
- Output format options
- Performance notes

## Real-World Examples

### Example 1: Auto Parts Site with Dropdown Menus

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.autoparts-retailer.com",
    "max_products": 2000,
    "interact_with_menus": true,
    "output_format": "json"
  }'
```

**What happens:**
1. Loads the homepage
2. Finds all dropdown/accordion elements (brands, categories, etc.)
3. Clicks each dropdown to discover hidden links
4. Crawls all discovered category pages
5. Auto-detects product pages and extracts: name, SKU, price, description, images
6. Returns JSON with all products

### Example 2: Complex E-Commerce with Infinite Scroll

```bash
curl -X POST http://localhost:8000/scrape \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://modern-ecommerce.com/search",
    "formats": ["json"],
    "actions": [
      {"type": "wait", "value": "networkidle"},
      {"type": "scroll"},
      {"type": "wait", "value": "1000"},
      {"type": "scroll"},
      {"type": "wait", "value": "networkidle"}
    ]
  }'
```

**What happens:**
1. Waits for page to fully load (networkidle)
2. Scrolls the page to trigger "load more" 
3. Waits for new content
4. Repeats scrolling/waiting
5. Extracts final rendered HTML/JSON

### Example 3: Large-Scale Crawling with Webhooks

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://massive-catalog.com",
    "max_products": 5000,
    "interact_with_menus": true,
    "webhook_url": "https://my-app.com/webhooks/crawl-done",
    "webhook_secret": "my-secret-key",
    "output_format": "ndjson"
  }'
```

**What happens:**
1. Starts crawling in the background
2. Crawls 5+ pages in parallel
3. When complete, POSTs to your webhook:
   ```json
   {
     "event": "discovery.completed",
     "job_id": "disc-abc123",
     "products_found": 4987,
     "result_url": "http://localhost:8001/api/discover/disc-abc123/results"
   }
   ```
4. Your app fetches results at the `result_url`

## Common Tasks

### Task 1: Crawl a website (one-off)

```bash
python QUICK_START_EXAMPLE.py "https://your-site.com"
```

### Task 2: Extract with custom JSON schema

```bash
curl -X POST http://localhost:8000/scrape \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "url": "https://site.com/product/123",
    "formats": ["json"],
    "schema": {
      "type": "object",
      "properties": {
        "warranty_years": {"type": "integer"},
        "color_options": {"type": "array", "items": {"type": "string"}}
      }
    }
  }'
```

### Task 3: Crawl an authenticated site (login required)

```bash
# Step 1: Authenticate
curl -X POST http://localhost:8000/authenticate \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "site": "https://dealer-portal.com",
    "credentials": {"username": "user", "password": "pass"}
  }'

# Step 2: Crawl (session is automatically used)
curl -X POST http://localhost:8000/crawl \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"seed_url": "https://dealer-portal.com/inventory", "max_pages": 200}'
```

### Task 4: Handle complex site with dropdowns AND pagination

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://complex-site.com",
    "max_products": 1000,
    "interact_with_menus": true,
    "interact_with_pagination": true,
    "per_page_delay_ms": 1000
  }'
```

### Task 5: Extract and enrich with LLM

```bash
# Step 1: Scrape raw content
content=$(curl -X POST http://localhost:8000/scrape \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"url": "..."}' | jq -r '.document.markdown')

# Step 2: Enrich with LLM
curl -X POST http://localhost:8000/enrich \
  -H "Authorization: Bearer $TOKEN" \
  -d "{
    \"document\": {\"markdown\": \"$content\"},
    \"instruction\": \"Extract technical specs and warranty terms\",
    \"provider\": \"anthropic\",
    \"model\": \"claude-opus-4-7\"
  }"
```

## Architecture Key Points

The platform maintains **strict separation of concerns**:

1. **Crawl4AI Containment** — Only one file (`orchestrator/crawl4ai_client.py`) imports/uses Crawl4AI
2. **Platform-Native Types** — All routers work with `ScrapeRequest` and `ExtractedDocument`, not Crawl4AI types
3. **Centralized Logging** — All modules use `slog.get_logger()` for unified observability
4. **Stateless Routers** — State lives in Redis + S3 cache, not in memory
5. **Single Responsibility** — Each router handles one concern: scrape, crawl, discover, enrich, monitor

This means:
- ✅ Easy to extend (add new routers)
- ✅ Easy to test (mock platform types)
- ✅ Easy to replace Crawl4AI if needed (update one module)
- ✅ Easy to scale (no server-to-server state sharing)

## Performance Tips

### For Speed
```json
{
  "max_concurrency": 5,
  "per_page_delay_ms": 200
}
```
**Crawls ~200 products/min**

### For Stability (Rate Limiting)
```json
{
  "max_concurrency": 1,
  "per_page_delay_ms": 2000
}
```
**Crawls ~30 products/min, unlikely to get blocked**

### For Massive Sites (5000+ products)
```json
{
  "max_products": 5000,
  "max_concurrency": 5,
  "webhook_url": "...",
  "output_format": "ndjson"
}
```
**Expect 30+ minutes; webhook notifies you when done**

## Troubleshooting

| Problem | Solution |
|---------|----------|
| 429 Too Many Requests | Increase `per_page_delay_ms` or reduce `max_concurrency` |
| Connection timeout | Increase `page_timeout_ms` or reduce `max_concurrency` |
| "No products found" | Check `interact_with_menus` is `true` if site has dropdowns |
| Discovery is slow | That's normal for complex sites; use webhooks instead of polling |
| Memory exhausted | Clear cache: `docker exec orchestrator redis-cli FLUSHDB` |
| Not getting authenticated results | Re-run `/authenticate` endpoint |

## Getting Help

1. **Check the logs:** `docker logs orchestrator`
2. **Monitor real-time:** http://localhost:8000/dashboard/
3. **Read API docs:** http://localhost:8000/docs (Swagger UI)
4. **Check metrics:** `curl http://localhost:8000/api/monitor/health`

## Next Steps

1. **Run the quick-start:** `python QUICK_START_EXAMPLE.py`
2. **Read the scenarios:** [ECOMMERCE_CRAWLING_GUIDE.md](./ECOMMERCE_CRAWLING_GUIDE.md)
3. **Choose your endpoint:** [ENDPOINT_COMPARISON.md](./ENDPOINT_COMPARISON.md)
4. **Deep dive:** [USER_GUIDE.md](./USER_GUIDE.md)

## Summary

| Task | Endpoint | Docs |
|------|----------|------|
| Single URL | `POST /scrape` | USER_GUIDE.md §3 |
| Site crawling | `POST /crawl` | USER_GUIDE.md §4 |
| Universal discovery | `POST /api/discover` | DISCOVERY_ENDPOINT.md |
| Browser actions | `/scrape` + actions | USER_GUIDE.md §5 |
| Authentication | `POST /authenticate` | USER_GUIDE.md §6 |
| LLM enrichment | `POST /enrich` | USER_GUIDE.md §7 |
| Monitoring | `GET /api/monitor/health` | Dashboard |

---

**You're ready. Start with the quick-start example and the endpoint comparison guide. Good luck! 🚀**
