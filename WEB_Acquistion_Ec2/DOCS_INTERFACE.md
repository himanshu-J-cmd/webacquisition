# API Documentation Interface Guide

The orchestrator provides multiple ways to explore and test the API.

## 🌐 Access Points

### Interactive API Explorer (Recommended)
```
http://localhost:8001/docs
```

**Swagger UI** — Interactive endpoint explorer. Test requests directly from the browser.

**Features:**
- ✅ Try out API calls without writing code
- ✅ See request/response schemas
- ✅ Auto-generated from code docstrings
- ✅ Real-time validation

### Alternative Documentation
```
http://localhost:8001/redoc
```

**ReDoc** — Clean, readable API documentation. Good for reading.

---

## 🚀 Quick Start in the Docs Interface

### 1. Universal Site Discovery (Try This First!)

Go to `/docs` → Find **discovery** section → Click on:
```
POST /api/discover
```

Click **"Try it out"** button.

**Example payload:**
```json
{
  "seed_url": "https://www.partshotlines.com",
  "output_format": "json",
  "max_products": 500,
  "interact_with_menus": true,
  "page_timeout_ms": 60000,
  "per_page_delay_ms": 200
}
```

Click **"Execute"** to start a discovery job.

**Response:**
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "queued",
  "seed_url": "https://www.partshotlines.com"
}
```

### 2. Check Job Progress

Go to `/docs` → Find **discovery** section → Click on:
```
GET /api/discover/{job_id}
```

Enter the `job_id` from step 1.

Click **"Execute"** to see:
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "completed",
  "products_found": 487,
  "pages_crawled": 156,
  "total_images": 2341
}
```

### 3. Get Results

Go to `/docs` → Find **discovery** section → Click on:
```
GET /api/discover/{job_id}/results
```

Enter the same `job_id`.

Click **"Execute"** to retrieve:
```json
{
  "format": "json",
  "count": 487,
  "products": [
    {
      "url": "https://example.com/product/1",
      "name": "Product Name",
      "sku": "SKU-001",
      "price": "$99.99",
      "category": "Category > Subcategory",
      "images": [...],
      ...
    },
    ...
  ]
}
```

---

## 📚 Other Key Endpoints

### Single URL Extraction
```
POST /api/scrape
```

Extract content from a single URL (markdown, HTML, JSON).

### Site Crawling
```
POST /api/crawl
```

Crawl a website, following internal links.

### Advanced Crawling (v.2.1)
```
POST /api/crawl
```

Crawl with webhooks, streaming, and monitoring.

### Schema-Based Extraction
```
POST /api/schema/extract
```

Extract structured data using CSS selectors (fast, no LLM).

### Data Enrichment
```
POST /api/enrich
```

LLM-based data enrichment and extraction.

### Authentication
```
POST /api/authenticate
```

Manage sessions and cookies for authenticated crawling.

---

## 💡 Tips for Using the Docs Interface

### 1. **Read the Descriptions**
Each endpoint has detailed description text. Read the docstring at the top of each section.

### 2. **Check the Schema**
Click the request/response schemas to see what fields are available and required.

### 3. **Use Examples**
The discovery endpoint includes example values:
```json
{
  "seed_url": "https://www.partshotlines.com",
  "output_format": "json",
  "max_products": 500
}
```

Click **"Fill in default values"** to pre-fill the form.

### 4. **Try Different Sites**
The `/api/discover` endpoint works for **any website**:

Examples to try:
- `https://www.partshotlines.com` (parts catalog)
- `https://www.electronics-retailer.com` (e-commerce)
- `https://www.machinery-supplier.com` (equipment)
- Any product/catalog site

### 5. **Monitor Long Jobs**
For large extractions (1000+ products), keep polling `/api/discover/{job_id}` to watch progress:

```json
"products_found": 100,
"pages_crawled": 25,
"total_images": 250
```

---

## 🔧 Common Tasks

### Extract from a new website
1. POST `/api/discover` with the site URL
2. Get the job_id from response
3. Poll `/api/discover/{job_id}` every 30 seconds
4. Once status="completed", GET `/api/discover/{job_id}/results`

### Extract specific product fields
1. POST `/api/scrape` for a single product URL
2. Set `formats: ["json"]` to get structured extraction
3. Optionally use `/api/schema/*` for custom field schemas

### Test a site before large extraction
1. POST `/api/scrape` on the homepage
2. See what content/fields are available
3. Then run `/api/discover` for full extraction

### Get results in CSV format
1. POST `/api/discover` with `output_format: "csv"`
2. Poll `/api/discover/{job_id}` until complete
3. GET `/api/discover/{job_id}/results`
4. Response includes CSV string

---

## 🎯 Discovery Endpoint Features

### URL Pattern Detection
Automatically detects product pages:
- `/product/`, `/item/`, `/part/`, `/detail/`
- `/catalog/`, `/model/`, `/equipment/`
- `?product=`, `?item=`, `?id=`, `?sku=`

### Field Extraction
Automatically extracts (if found on page):
- `name` — Product title
- `sku` — SKU, part number, item number
- `price` — Price with currency
- `category` — Category path
- `description` — Product description
- `images` — Product images (URLs)
- `image_count` — Number of images

### Menu Interaction
With `interact_with_menus: true`:
- Clicks dropdown buttons
- Expands accordions
- Scrolls for lazy-loaded content
- Discovers all menu links

---

## ⚡ Performance Tips

**Large Extractions (1000+ products):**
1. Set `per_page_delay_ms: 300` or higher (be respectful)
2. Set `max_concurrency: 3-5` (avoid overloading target)
3. Use `interact_with_menus: true` to find all products
4. Use webhooks for notification when complete

**Speed Over Accuracy:**
1. Set `max_products: 100` for quick test
2. Set `page_timeout_ms: 30000` for faster processing
3. Set `interact_with_menus: false` if not needed

---

## 🐛 Troubleshooting in the Docs Interface

### No products found?
1. Check `seed_url` is correct and accessible
2. Try `/api/scrape` on the same URL first to verify it loads
3. Set `interact_with_menus: true` to find hidden links
4. Check that the site has product pages with standard URL patterns

### Job still running after 1 hour?
1. Check job status: GET `/api/discover/{job_id}`
2. Verify `pages_crawled` is incrementing
3. Check orchestrator logs for errors
4. May need to adjust `per_page_delay_ms` or `page_timeout_ms`

### Results are empty?
1. GET `/api/discover/{job_id}/results` might return 404 if still running
2. Check job status first with GET `/api/discover/{job_id}`
3. If status="completed" but no results, check product URL patterns don't match

---

## 📖 Full Documentation

For detailed information, see:
- [DISCOVERY_ENDPOINT.md](./DISCOVERY_ENDPOINT.md) — Complete discovery guide
- [OPTIMIZATIONS_GUIDE.md](./OPTIMIZATIONS_GUIDE.md) — Advanced features
- [USER_GUIDE.md](./USER_GUIDE.md) — Full API reference
- `/docs` (interactive) — Try all endpoints

---

## 🎓 Learning Path

**Beginner:**
1. Visit `/docs`
2. Try POST `/api/discover` with partshotlines.com
3. Poll the job until complete
4. View the results

**Intermediate:**
1. Try different sites with `/api/discover`
2. Use `/api/scrape` for single URL extraction
3. Try `/api/crawl` for site crawling
4. Use webhooks for notifications

**Advanced:**
1. Custom schemas with `/api/schema/*`
2. Batch processing with `/api/crawl` and streaming
3. Session management with `/api/authenticate`
4. Data enrichment with `/api/enrich`

---

**Start exploring:** http://localhost:8001/docs
