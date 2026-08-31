# Getting Started with Universal Site Discovery

Extract product data from **any website** in 3 minutes.

## ⚡ 60-Second Quick Start

### 1. Start the Orchestrator
```bash
cd c:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition
python orchestrator/main.py
```

Output:
```
INFO:     Uvicorn running on http://0.0.0.0:8001
```

### 2. Open the API Docs
Visit: **http://localhost:8001/docs**

### 3. Try Discovery
1. Find **POST /api/discover** section
2. Click **"Try it out"**
3. Replace `seed_url` with any website:
   ```json
   {
     "seed_url": "https://www.partshotlines.com"
   }
   ```
4. Click **"Execute"**
5. Copy the `job_id` from response

### 4. Check Progress
1. Find **GET /api/discover/{job_id}**
2. Click **"Try it out"**
3. Paste the `job_id`
4. Click **"Execute"**
5. Wait until `status: "completed"`

### 5. Get Results
1. Find **GET /api/discover/{job_id}/results**
2. Paste the same `job_id`
3. Click **"Execute"**
4. View the extracted products

✅ **Done!** You've extracted products from the website.

---

## 🎯 What You Just Did

| Step | Action | Result |
|------|--------|--------|
| 1 | Started orchestrator | API server running on port 8001 |
| 2 | Opened docs | Interactive Swagger UI interface |
| 3 | Posted discovery request | Job created with unique ID |
| 4 | Polled job status | Monitored crawl progress |
| 5 | Retrieved results | Got extracted product data |

---

## 📋 What Gets Extracted

For each product found, you get:

```json
{
  "url": "https://example.com/product/123",
  "name": "Product Name",
  "sku": "SKU-12345",
  "price": "$99.99",
  "category": "Category > Subcategory",
  "description": "Product description...",
  "image_count": 5,
  "images": [
    "https://example.com/img1.jpg",
    "https://example.com/img2.jpg",
    ...
  ]
}
```

---

## 🌐 Works for Any Website

The endpoint automatically detects product pages and fields. Try these:

| Site Type | Example URL |
|-----------|------------|
| Parts Catalog | `https://www.partshotlines.com` |
| E-commerce | `https://www.amazon.com` |
| Equipment Supplier | `https://www.machinery-supplier.com` |
| Electronics Retailer | `https://www.electronics-store.com` |
| Any product site | `https://any-site-with-products.com` |

---

## 🔄 Full Workflow

```
┌─────────────────┐
│   Start Job     │
│  POST /discover │
│  {seed_url}     │
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│   Crawling...   │
│  Auto-discover  │
│  product pages  │
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│ Poll Progress   │
│ GET /discover   │
│  /{job_id}      │
└────────┬────────┘
         │
    Wait for
   completion
         │
         ↓
┌─────────────────┐
│ Get Results     │
│ GET /discover   │
│/{job_id}/results│
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│ JSON/CSV Data   │
│ All products    │
│ All images      │
└─────────────────┘
```

---

## 💻 Command Line Alternative

If you prefer CLI (without the browser):

```python
# test_discovery.py is already included
python test_discovery.py https://www.example-catalog.com
```

The script:
1. Starts a discovery job
2. Automatically polls for completion
3. Displays results
4. Saves to JSON file

---

## 📊 Expected Results

**Small site (100-500 products):**
- Time: 5-15 minutes
- Images: 500-2500

**Medium site (500-2000 products):**
- Time: 20-60 minutes
- Images: 2500-10000

**Large site (2000+ products):**
- Time: 1-4 hours
- Images: 10000+

⏱️ **Tip:** Start with `max_products: 100` for a quick test.

---

## 🔧 Customization

### Extract Fewer Products (Faster)
```json
{
  "seed_url": "https://example.com",
  "max_products": 100
}
```

### Extract More Products (Slower)
```json
{
  "seed_url": "https://example.com",
  "max_products": 5000,
  "per_page_delay_ms": 300
}
```

### CSV Output Instead of JSON
```json
{
  "seed_url": "https://example.com",
  "output_format": "csv"
}
```

### Skip Menu Interaction (Faster)
```json
{
  "seed_url": "https://example.com",
  "interact_with_menus": false
}
```

### Webhook Notification When Done
```json
{
  "seed_url": "https://example.com",
  "webhook_url": "https://my-app.com/webhook",
  "webhook_secret": "my-secret"
}
```

---

## 🎓 Next Steps

### Try Different Sites
Test the endpoint with different websites:
```bash
python test_discovery.py https://www.site1.com
python test_discovery.py https://www.site2.com
python test_discovery.py https://www.site3.com
```

### Read the Full Docs
- [DISCOVERY_ENDPOINT.md](./DISCOVERY_ENDPOINT.md) — Complete reference
- [DOCS_INTERFACE.md](./DOCS_INTERFACE.md) — How to use the API explorer
- [OPTIMIZATIONS_GUIDE.md](./OPTIMIZATIONS_GUIDE.md) — Advanced features

### Try Other Endpoints
In the docs interface (`/docs`):
- **POST /api/scrape** — Single URL extraction
- **POST /api/crawl** — Site crawling
- **POST /api/schema/*** — Custom schemas

### Integrate with Your App
```python
import httpx

response = httpx.post("http://localhost:8001/api/discover", json={
    "seed_url": "https://example.com",
    "max_products": 500
})

job_id = response.json()["job_id"]

# Poll for results...
```

---

## ⚙️ Architecture

```
┌─────────────────────────────────────┐
│   Your Application                  │
└──────────────┬──────────────────────┘
               │
               ↓ (HTTP requests)
┌─────────────────────────────────────┐
│   Orchestrator (port 8001)          │
│   - Crawl4AI client                 │
│   - Redis job tracking              │
│   - L1/L2 caching                   │
│   - Domain locking                  │
└──────────┬──────────────────────────┘
           │
           ├─→ Crawl4AI (crawling)
           ├─→ Redis (state)
           └─→ S3 (caching)
```

---

## 🐛 Troubleshooting

### "Connection refused"
- Make sure orchestrator is running: `python orchestrator/main.py`
- Check port 8001 is available

### "No products found"
- Check the `seed_url` is correct
- Try `/docs` → **POST /api/scrape** with the same URL to verify it loads
- The site might not have auto-detectable product pages

### "Job still running"
- Large sites take time. Check progress with GET `/api/discover/{job_id}`
- If `pages_crawled` is increasing, it's working
- Be patient for large extractions (1000+ products)

### "Empty results"
- Make sure `status: "completed"` before getting results
- Check that product pages exist on the site
- Try enabling `interact_with_menus: true` if pages are hidden behind dropdowns

---

## ✅ Verification Checklist

- [ ] Orchestrator running on port 8001
- [ ] Can access http://localhost:8001/docs
- [ ] Can POST /api/discover with a seed_url
- [ ] Can poll /api/discover/{job_id} for progress
- [ ] Can GET /api/discover/{job_id}/results when complete
- [ ] Results contain product data with URLs, names, SKUs, prices, images

---

## 🚀 You're Ready!

You now have a universal product extraction tool that works with **any website**. 

Start with `/docs` and try extracting from different sites. The system will automatically:
1. Discover all product pages
2. Extract structured data
3. Collect images
4. Return results in JSON, CSV, or NDJSON

**Happy scraping!** 🎉
