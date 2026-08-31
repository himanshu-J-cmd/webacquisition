# 🔍 Universal Site Discovery & Product Extraction

Extract product data from **any website** — automatically discover pages, extract structured data, collect images.

## ⚡ Quick Start (3 minutes)

```bash
# 1. Start the orchestrator
python orchestrator/main.py

# 2. Open the API docs
# Visit: http://localhost:8001/docs

# 3. Find POST /api/discover, click "Try it out", fill in:
{
  "seed_url": "https://www.any-website.com"
}

# 4. Click Execute, save the job_id
# 5. Poll /api/discover/{job_id} until status="completed"
# 6. Get results from /api/discover/{job_id}/results
```

**Or use the test script:**
```bash
python test_discovery.py https://www.any-website.com
```

---

## 📚 Documentation

| Document | Purpose |
|----------|---------|
| **[GETTING_STARTED.md](./GETTING_STARTED.md)** | 👈 **START HERE** — 60-second quick start |
| **[DOCS_INTERFACE.md](./DOCS_INTERFACE.md)** | How to use the interactive API docs (/docs) |
| **[DISCOVERY_ENDPOINT.md](./DISCOVERY_ENDPOINT.md)** | Complete API reference & examples |
| **[OPTIMIZATIONS_GUIDE.md](./OPTIMIZATIONS_GUIDE.md)** | Advanced features & performance tuning |
| **[USER_GUIDE.md](./USER_GUIDE.md)** | Full platform API reference |

---

## 🎯 What It Does

1. **Discovers** all product/item pages on a website
2. **Extracts** structured data:
   - Product name
   - SKU/part number/item number
   - Price
   - Category/breadcrumb
   - Description
   - Images (all product images)
3. **Returns** results in JSON, CSV, or NDJSON format

---

## 🌐 Works for Any Website

- ✅ E-commerce sites (Amazon-like)
- ✅ Parts catalogs (auto parts, electronics, machinery)
- ✅ Equipment suppliers
- ✅ Inventory systems
- ✅ **Any site with product detail pages**

**Examples:**
```
https://www.partshotlines.com          → Parts catalog
https://www.electronics-retailer.com   → E-commerce
https://www.machinery-supplier.com     → Equipment catalog
```

---

## 📡 API Endpoints

### Universal Discovery
```
POST /api/discover
{
  "seed_url": "https://any-site.com",
  "max_products": 500,
  "output_format": "json"
}
```

Returns a `job_id`. Then:

```
GET /api/discover/{job_id}           → Check progress
GET /api/discover/{job_id}/results   → Get extracted data
```

### Single URL Extraction
```
POST /api/scrape
{
  "url": "https://example.com/product/1",
  "formats": ["markdown", "json"]
}
```

### Site Crawling
```
POST /api/crawl
{
  "seed_url": "https://example.com",
  "max_pages": 50
}
```

---

## 💾 What Gets Extracted

**For each product:**
```json
{
  "url": "https://example.com/product/123",
  "name": "Product Name",
  "sku": "SKU-12345",
  "price": "$99.99",
  "category": "Category > Subcategory",
  "description": "Product description text...",
  "image_count": 5,
  "images": [
    "https://example.com/image1.jpg",
    "https://example.com/image2.jpg",
    ...
  ]
}
```

**In CSV:**
```csv
url,name,sku,price,category,description,image_count,images
https://...,Product A,SKU-001,$29.99,Cat > Subcat,Description...,3,img1.jpg | img2.jpg | img3.jpg
```

---

## ⚙️ Features

- 🔍 **Automatic Discovery** — Finds product pages via URL pattern detection
- 🧠 **Smart Field Extraction** — Detects name, SKU, price, category via heuristics
- 📸 **Image Collection** — Extracts all product images
- 🔗 **Menu Interaction** — Clicks dropdowns, expands accordions for hidden content
- 💾 **Multiple Formats** — JSON, CSV, NDJSON output
- 🚀 **Batch Processing** — Extract 1000s of products in one job
- 🔄 **Streaming** — Real-time result streaming for large jobs
- 📊 **Job Tracking** — Progress monitoring via Redis
- 💾 **Caching** — L1/L2 cache to avoid re-crawling
- ⏱️ **Domain Locking** — Rate limiting per domain
- 🔔 **Webhooks** — Optional notifications when jobs complete
- 📊 **Monitoring** — Real-time metrics dashboard

---

## 🚀 Getting Started

### 1. Read the Quick Start
👉 **[GETTING_STARTED.md](./GETTING_STARTED.md)** — 5 minute read

### 2. Start the Orchestrator
```bash
python orchestrator/main.py
```

### 3. Open the Docs
Visit: **http://localhost:8001/docs**

### 4. Try Discovery
Find **POST /api/discover**, click "Try it out", paste a website URL.

### 5. Monitor Progress
Poll **GET /api/discover/{job_id}** until `status: "completed"`

### 6. Get Results
Call **GET /api/discover/{job_id}/results**

---

## 💻 Python Example

```python
import httpx
import time

client = httpx.Client(base_url="http://localhost:8001")

# Start discovery
response = client.post("/api/discover", json={
    "seed_url": "https://www.partshotlines.com",
    "max_products": 500,
    "output_format": "json"
})

job_id = response.json()["job_id"]
print(f"Job started: {job_id}")

# Poll for completion
while True:
    status = client.get(f"/api/discover/{job_id}").json()
    print(f"Status: {status['status']} | Products: {status['products_found']}")
    
    if status["status"] == "completed":
        break
    
    time.sleep(10)

# Get results
results = client.get(f"/api/discover/{job_id}/results").json()
products = results["products"]

print(f"\nExtracted {len(products)} products")
for product in products[:3]:
    print(f"  • {product['name']} ({product['sku']}) - {product['price']}")
```

---

## 🎓 Architecture

```
User Request (any website)
         ↓
POST /api/discover
         ↓
Orchestrator starts job
         ↓
Crawl4AI crawls pages
         ↓
Auto-detect products
         ↓
Extract fields (name, SKU, price, images)
         ↓
Store in Redis
         ↓
Return results (JSON/CSV/NDJSON)
```

**Infrastructure:**
- **Crawl4AI** — Web crawling & rendering
- **Redis** — Job state & caching
- **S3** (optional) — Result storage
- **FastAPI** — REST API

---

## 📊 Performance

| Site Size | Time | Products | Images |
|-----------|------|----------|--------|
| Small (100-500) | 5-15 min | 100-500 | 500-2500 |
| Medium (500-2000) | 20-60 min | 500-2000 | 2500-10000 |
| Large (2000+) | 1-4 hrs | 2000+ | 10000+ |

⏱️ **Tip:** Start with `max_products: 100` for testing.

---

## 🔧 Customization

### Faster (fewer products)
```json
{
  "seed_url": "https://example.com",
  "max_products": 100,
  "interact_with_menus": false
}
```

### Slower (more products)
```json
{
  "seed_url": "https://example.com",
  "max_products": 5000,
  "per_page_delay_ms": 500
}
```

### CSV Output
```json
{
  "seed_url": "https://example.com",
  "output_format": "csv"
}
```

### With Webhook
```json
{
  "seed_url": "https://example.com",
  "webhook_url": "https://my-app.com/webhook",
  "webhook_secret": "secret-key"
}
```

---

## 🐛 Troubleshooting

**No products found?**
→ Check seed_url is correct. Try `/api/scrape` on it first.

**Job still running?**
→ It's working. Large sites take time. Check `pages_crawled` incrementing.

**Empty results?**
→ Make sure `status: "completed"` before getting results.

**Connection refused?**
→ Start the orchestrator: `python orchestrator/main.py`

See [DOCS_INTERFACE.md](./DOCS_INTERFACE.md) for more troubleshooting.

---

## 📖 Full Documentation

- **[GETTING_STARTED.md](./GETTING_STARTED.md)** — Quick start guide
- **[DOCS_INTERFACE.md](./DOCS_INTERFACE.md)** — Using /docs interface
- **[DISCOVERY_ENDPOINT.md](./DISCOVERY_ENDPOINT.md)** — Complete API reference
- **[OPTIMIZATIONS_GUIDE.md](./OPTIMIZATIONS_GUIDE.md)** — Advanced features
- **[USER_GUIDE.md](./USER_GUIDE.md)** — Full platform reference

---

## 🎯 Use Cases

1. **Competitor Price Monitoring** — Track prices across sites
2. **Product Catalog Building** — Scrape supplier catalogs
3. **Data Acquisition** — Build datasets for analysis
4. **Inventory Sync** — Auto-sync product data from suppliers
5. **Market Research** — Analyze product offerings
6. **API Aggregation** — Combine data from multiple sources

---

## ✅ Status

✅ Universal site discovery — **Complete**  
✅ Multi-site capability — **Complete**  
✅ Structured extraction — **Complete**  
✅ API documentation — **Complete**  
✅ CLI testing tools — **Complete**  
✅ Production ready — **Yes**

---

## 🚀 Next Steps

1. **[Read GETTING_STARTED.md](./GETTING_STARTED.md)** (5 minutes)
2. **Start orchestrator** (`python orchestrator/main.py`)
3. **Visit /docs** (http://localhost:8001/docs)
4. **Try discovery** with your first website
5. **Explore other endpoints** (scrape, crawl, enrich, schema)

---

**Questions?** Check [DOCS_INTERFACE.md](./DOCS_INTERFACE.md) troubleshooting section.

**Ready?** Let's extract some data! 🎉
