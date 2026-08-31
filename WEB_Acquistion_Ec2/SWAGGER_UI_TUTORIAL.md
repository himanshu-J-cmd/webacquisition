# Complete Tutorial: Using the Interactive Swagger UI Docs Interface

The platform provides an **interactive API browser** where you can test crawling operations directly without writing code.

## Access the Docs Interface

### Main API Explorer
```
http://localhost:8001/docs
```

This opens the **Swagger UI** where you can:
- ✅ Test all API endpoints
- ✅ See live request/response examples
- ✅ No coding required
- ✅ Works for all scenarios

### Alternative: ReDoc (Read-only)
```
http://localhost:8001/redoc
```

Clean documentation format (good for reading, not testing).

---

## Step-by-Step: Crawl Any E-Commerce Site

### 1. Open the Docs Interface

**Browser URL:** `http://localhost:8001/docs`

You'll see:
```
🚀 Scraping Platform Orchestrator (v2.1.0)

Sections:
├── discovery        🔍 Universal site discovery & product extraction
├── scrape           Extract content from a single URL
├── crawl            Crawl a website following internal links
├── crawl-v2.1       Advanced crawling with webhooks, streaming, monitoring
├── authenticate     Session management and cookie handling
├── enrich           LLM-based data enrichment and extraction
├── schema           Schema generation and validation
└── monitor          Job tracking, metrics, and health monitoring
```

### 2. Click on the DISCOVERY Section

Expand the **discovery** section to see:

```
POST /api/discover              Start a discovery job
GET /api/discover/{job_id}      Get job status
GET /api/discover/{job_id}/results  Get results
```

### 3. Click "POST /api/discover"

This is where you start crawling any website.

The endpoint description says:
```
POST /api/discover

Start discovering products on any website.

This endpoint intelligently crawls a seed URL, discovers 
category/product pages, and extracts structured data 
(name, SKU, price, images, category, description).

Works for:
✅ Any e-commerce site
✅ Any parts/equipment catalog
✅ Any product listing site
✅ Handles dropdowns, menus, pagination automatically
```

### 4. Click "Try It Out"

A form appears. You'll see pre-filled example values:

```
seed_url: "https://www.partshotlines.com"
output_format: "json"
max_products: 500
interact_with_menus: true
interact_with_pagination: false
page_timeout_ms: 60000
per_page_delay_ms: 200
webhook_url: (optional)
webhook_secret: (optional)
```

### 5. Modify for Your Target Site

**Example 1: Auto Parts Site with Dropdowns**

```json
{
  "seed_url": "https://www.autoparts-retailer.com",
  "output_format": "json",
  "max_products": 1000,
  "interact_with_menus": true,
  "interact_with_pagination": false,
  "page_timeout_ms": 60000,
  "per_page_delay_ms": 500,
  "max_concurrency": 3
}
```

**Example 2: E-Commerce with Pagination**

```json
{
  "seed_url": "https://www.electronics-retailer.com",
  "output_format": "json",
  "max_products": 2000,
  "interact_with_menus": true,
  "interact_with_pagination": true,
  "page_timeout_ms": 90000,
  "per_page_delay_ms": 1000
}
```

**Example 3: Massive Catalog with Webhook**

```json
{
  "seed_url": "https://massive-catalog.com",
  "output_format": "json",
  "max_products": 5000,
  "interact_with_menus": true,
  "interact_with_pagination": true,
  "per_page_delay_ms": 500,
  "webhook_url": "https://my-app.com/webhooks/done",
  "webhook_secret": "my-secret-key"
}
```

### 6. Click "Execute"

The request is sent to the API.

**Response (202 Accepted):**
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "queued",
  "seed_url": "https://www.autoparts-retailer.com",
  "message": "Discovery started. Poll /api/discover/disc-a1b2c3d4e5f6 for results."
}
```

**Copy the `job_id`** — you'll need it for the next steps.

---

## Step-by-Step: Check Progress

### 1. Click "GET /api/discover/{job_id}"

This endpoint checks the status of your discovery job.

### 2. Click "Try It Out"

The form appears with a parameter field:

```
job_id: [text input box]
```

### 3. Paste Your Job ID

From the previous step, paste the `job_id`:

```
job_id: disc-a1b2c3d4e5f6
```

### 4. Click "Execute"

**Response:**
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "running",
  "seed_url": "https://www.autoparts-retailer.com",
  "products_found": 247,
  "pages_crawled": 58,
  "total_images": 892,
  "created_at": "2026-05-15T14:30:00Z",
  "updated_at": "2026-05-15T14:35:00Z"
}
```

**Possible status values:**
- `queued` — Job waiting to start
- `running` — Actively crawling (shows progress)
- `completed` — Done! Results ready
- `failed` — Error occurred
- `cancelled` — Job was cancelled

### 5. Repeat Until Complete

Keep executing until `status: "completed"`.

**Typical times:**
- Simple site (100 products): 2-5 minutes
- Medium site (500 products): 5-15 minutes
- Large site (2000+ products): 30+ minutes

---

## Step-by-Step: Retrieve Results

### 1. Click "GET /api/discover/{job_id}/results"

This endpoint retrieves the extracted products.

### 2. Click "Try It Out"

### 3. Paste Your Job ID

```
job_id: disc-a1b2c3d4e5f6
```

### 4. Click "Execute"

**Response (JSON array):**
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
    },
    ...
  ]
}
```

### 5. Save the Results

**In Swagger UI:**
1. Click the response text
2. Right-click → "Save As"
3. Save as `products.json`

**Or copy/paste** the JSON into a text editor.

---

## Other Common Tasks in Swagger UI

### Task: Scrape a Single Product Page

**Endpoint:** `POST /api/scrape`

**Steps:**
1. Click on **scrape** section
2. Click `POST /api/scrape`
3. Click "Try It Out"
4. Fill in:
   ```json
   {
     "url": "https://example.com/product/123",
     "formats": ["markdown", "json"],
     "schema": {
       "type": "object",
       "properties": {
         "name": {"type": "string"},
         "price": {"type": "number"},
         "sku": {"type": "string"}
       }
     }
   }
   ```
5. Click "Execute"

**Response:**
```json
{
  "status": "ok",
  "document": {
    "markdown": "# Product Name\n\n...",
    "html": "<h1>Product Name</h1>...",
    "json_data": {
      "name": "Product Name",
      "price": 99.99,
      "sku": "SKU-123"
    },
    "source_url": "https://example.com/product/123",
    "fetched_at": "2026-05-15T14:30:00Z",
    "cached": false,
    "cache_tier": null
  }
}
```

### Task: Scrape with Browser Actions (Clicks, Scrolls)

**Endpoint:** `POST /api/scrape`

**Example: Click a tab, then scroll**

```json
{
  "url": "https://example.com/product/456",
  "formats": ["markdown", "json"],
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
    },
    {
      "type": "wait",
      "value": "networkidle",
      "timeout_ms": 5000
    }
  ]
}
```

### Task: Crawl a Website (Follow Links)

**Endpoint:** `POST /api/crawl`

**Steps:**
1. Click on **crawl** section
2. Click `POST /api/crawl`
3. Click "Try It Out"
4. Fill in:
   ```json
   {
     "seed_url": "https://example.com/products",
     "include_paths": ["/product/*", "/item/*"],
     "exclude_paths": ["/admin/*"],
     "max_pages": 200,
     "per_domain_delay_ms": 1000
   }
   ```
5. Click "Execute"

**Response:**
```json
{
  "status": "accepted",
  "job_id": "crawl-xyz789"
}
```

Then poll with `GET /api/crawl/{job_id}` (same as discovery).

### Task: Login to a Site, Then Crawl

**Step 1: Authenticate**

**Endpoint:** `POST /api/authenticate`

```json
{
  "site": "https://dealer-portal.com",
  "credentials": {
    "username": "your-username",
    "password": "your-password"
  }
}
```

**Response:**
```json
{
  "status": "ok",
  "site": "https://dealer-portal.com",
  "message": "Authentication successful"
}
```

**Step 2: Crawl (Session is Automatically Used)**

**Endpoint:** `POST /api/crawl`

```json
{
  "seed_url": "https://dealer-portal.com/inventory",
  "max_pages": 500
}
```

The platform automatically uses the cached session.

### Task: Enrich Extracted Data with LLM

**Endpoint:** `POST /api/enrich`

**Steps:**
1. First, scrape a product:
   ```json
   {
     "url": "https://example.com/product/123",
     "formats": ["markdown"]
   }
   ```

2. Copy the markdown from the response

3. Click on **enrich** section
4. Click `POST /api/enrich`
5. Click "Try It Out"
6. Fill in:
   ```json
   {
     "document": {
       "markdown": "[paste the markdown from step 2]"
     },
     "instruction": "Extract the warranty period and battery life from this product description. Return as JSON.",
     "provider": "anthropic",
     "model": "claude-opus-4-7"
   }
   ```
7. Click "Execute"

**Response:**
```json
{
  "status": "ok",
  "result": {
    "warranty_period": "5 years",
    "battery_life": "20 hours",
    "quick_notes": "Premium build quality, excellent for professional use"
  }
}
```

---

## Parameter Reference

### Universal Discovery Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `seed_url` | string | **required** | Website to crawl |
| `output_format` | string | `"json"` | Format: `"json"`, `"csv"`, `"ndjson"` |
| `max_products` | integer | `500` | Maximum products to extract |
| `max_concurrency` | integer | `5` | Parallel crawl threads (1-10) |
| `interact_with_menus` | boolean | `true` | Click dropdowns/accordions |
| `interact_with_pagination` | boolean | `false` | Click "Next" pagination buttons |
| `page_timeout_ms` | integer | `60000` | Page load timeout (ms) |
| `per_page_delay_ms` | integer | `200` | Delay between page crawls (ms) |
| `webhook_url` | string | `null` | Optional: webhook for completion |
| `webhook_secret` | string | `null` | Optional: HMAC secret for webhook |

### Browser Action Types

| Type | Required Fields | Example |
|------|---|---|
| `click` | `selector` | `{"type": "click", "selector": ".load-more"}` |
| `scroll` | (optional: `selector`) | `{"type": "scroll"}` |
| `type` | `selector`, `value` | `{"type": "type", "selector": "#search", "value": "widget"}` |
| `wait` | `selector` OR `value` | `{"type": "wait", "selector": ".result"}` |
| `js_eval` | `script` | `{"type": "js_eval", "script": "window.data"}` |
| `screenshot` | (none) | `{"type": "screenshot"}` |

---

## Tips & Tricks

### Tip 1: Use the Schema Section

Click on request/response schemas to understand parameters:
- Green text = required fields
- Default values shown
- Type validation explained

### Tip 2: Copy the cURL Command

Under **Execute**, click "cURL" to see the command:

```bash
curl -X POST "http://localhost:8001/api/discover" \
  -H "Content-Type: application/json" \
  -d '{...}'
```

Use this in your terminal or scripts.

### Tip 3: Check Timeout on Large Sites

For sites with lots of products, increase `page_timeout_ms`:

```json
{
  "seed_url": "https://slow-site.com",
  "page_timeout_ms": 120000,
  "interact_with_menus": true
}
```

### Tip 4: Use JSON Format First

Start with `output_format: "json"` for easiest viewing. Later, use `"csv"` or `"ndjson"` for big datasets.

### Tip 5: Monitor Dashboard While Crawling

In another browser tab, open:
```
http://localhost:8000/dashboard/
```

Watch real-time progress while your discovery job runs.

### Tip 6: Test on Small Dataset First

Start with `max_products: 100` to test, then increase:

```json
{
  "seed_url": "...",
  "max_products": 100  // ← Test first
}
```

Once working, increase to `1000` or `5000`.

### Tip 7: Respect Rate Limits

If getting 429 errors, increase delay:

```json
{
  "per_page_delay_ms": 2000,    // ← Increase this
  "max_concurrency": 1           // ← Or reduce this
}
```

---

## Complete Workflow Example

### Your Goal: Extract 500 products from an auto parts website

**Step 1: Open Swagger UI**
```
http://localhost:8001/docs
```

**Step 2: Start Discovery**
- Click **discovery** → `POST /api/discover`
- Click "Try It Out"
- Fill in:
  ```json
  {
    "seed_url": "https://www.autoparts-retailer.com",
    "max_products": 500,
    "interact_with_menus": true,
    "output_format": "json"
  }
  ```
- Click "Execute"
- **Copy the job_id** from response

**Step 3: Monitor Progress**
- Click `GET /api/discover/{job_id}`
- Click "Try It Out"
- Paste the job_id
- Click "Execute" every 30 seconds
- Watch `products_found` and `pages_crawled` increase

**Step 4: Get Results**
- When `status: "completed"`, click `GET /api/discover/{job_id}/results`
- Click "Try It Out"
- Paste the job_id
- Click "Execute"
- **Copy the JSON response**

**Step 5: Save Results**
- Open a text editor
- Paste the JSON
- Save as `products.json`

**Done!** You now have 500 extracted products with all fields.

---

## Troubleshooting

### Problem: "Connection timeout"
**Solution:** Increase `page_timeout_ms`:
```json
{
  "page_timeout_ms": 120000  // 120 seconds
}
```

### Problem: "429 Too Many Requests"
**Solution:** Increase delay between requests:
```json
{
  "per_page_delay_ms": 2000,  // 2 seconds
  "max_concurrency": 1         // Serial crawling
}
```

### Problem: "No products found"
**Possible causes:**
1. Site has dropdowns/menus but `interact_with_menus` is `false`
   - **Solution:** Set to `true`
2. Product page URLs don't match standard patterns
   - **Solution:** Check if site uses custom URL structure (rare)

### Problem: Job is taking very long
**This is normal** for complex sites with dropdowns and lots of products.
- Expected: ~1-5 minutes for 100 products
- Expected: ~30+ minutes for 5000 products
- **Solution:** Use webhooks to avoid constant polling

### Problem: Dashboard shows "Memory exhausted"
**Solution:** Clear the cache
```bash
docker exec orchestrator redis-cli FLUSHDB
```

---

## Summary

| Goal | Endpoint | Method |
|------|----------|--------|
| Crawl any website | `POST /api/discover` | Swagger UI → Try It Out |
| Check progress | `GET /api/discover/{job_id}` | Swagger UI → Try It Out |
| Get results | `GET /api/discover/{job_id}/results` | Swagger UI → Try It Out |
| Single URL | `POST /api/scrape` | Swagger UI → Try It Out |
| Follow links | `POST /api/crawl` | Swagger UI → Try It Out |
| Authenticate | `POST /api/authenticate` | Swagger UI → Try It Out |
| Enrich data | `POST /api/enrich` | Swagger UI → Try It Out |

**You're ready to crawl any website using the Swagger UI! Start with `/api/discover` on a test site. 🚀**
