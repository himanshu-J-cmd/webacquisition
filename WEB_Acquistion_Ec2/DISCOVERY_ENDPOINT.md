# Universal Site Discovery & Product Extraction

The `/api/discover` endpoint intelligently crawls **any website** and extracts product/item data.

## How It Works

1. **Load seed URL** with menu/dropdown interaction to discover all pages
2. **Detect product pages** via URL patterns (works across different sites)
3. **Auto-extract fields** (name, SKU, price, images, category) with intelligent heuristics
4. **Handle pagination** and category browsing
5. **Return results** in JSON, CSV, or NDJSON format

## Works For

- **E-commerce sites** (Amazon, eBay-like)
- **Parts/components catalogs** (auto parts, electronics, machinery)
- **Equipment listings** (industrial equipment, machinery)
- **Inventory systems** (any site with product detail pages)
- **1000s of different websites** — not site-specific

## Quick Start

### Starting a Discovery Job

```bash
curl -X POST http://localhost:8001/api/discover \
  -H "Content-Type: application/json" \
  -d '{
    "seed_url": "https://www.example-catalog.com",
    "max_products": 500,
    "output_format": "json"
  }'
```

Response:
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "queued",
  "seed_url": "https://www.example-catalog.com",
  "message": "Discovery started. Poll /api/discover/disc-a1b2c3d4e5f6 for results."
}
```

### Polling for Completion

```bash
curl http://localhost:8001/api/discover/disc-a1b2c3d4e5f6
```

Response:
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "completed",
  "seed_url": "https://www.example-catalog.com",
  "products_found": 487,
  "pages_crawled": 156,
  "total_images": 2341
}
```

### Retrieving Results

```bash
curl http://localhost:8001/api/discover/disc-a1b2c3d4e5f6/results
```

Returns JSON array of products:
```json
{
  "format": "json",
  "count": 487,
  "products": [
    {
      "url": "https://example.com/product/12345",
      "name": "Industrial Widget XYZ",
      "sku": "WID-12345",
      "price": "$99.99",
      "category": "Industrial > Widgets > Heavy Duty",
      "description": "Professional grade widget for industrial use...",
      "image_count": 5,
      "images": [
        "https://example.com/images/widget-1.jpg",
        "https://example.com/images/widget-2.jpg",
        ...
      ]
    },
    ...
  ]
}
```

## Request Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `seed_url` | string | **required** | Website to crawl (any domain) |
| `output_format` | string | "json" | Format: `"json"`, `"csv"`, or `"ndjson"` |
| `max_products` | integer | 500 | Maximum products to extract |
| `max_concurrency` | integer | 5 | Parallel crawl threads |
| `interact_with_menus` | boolean | true | Click dropdowns/expand accordions |
| `interact_with_pagination` | boolean | false | Click "Next" pagination buttons |
| `page_timeout_ms` | integer | 60000 | Page load timeout in ms |
| `per_page_delay_ms` | integer | 200 | Delay between page crawls (rate limiting) |
| `webhook_url` | string | null | Optional: webhook for completion notification |
| `webhook_secret` | string | null | Optional: HMAC secret for webhook signing |

## Extracted Fields

All products are automatically extracted with these fields (if found on page):

| Field | Type | Description |
|-------|------|-------------|
| `url` | string | Product page URL |
| `name` | string | Product name/title |
| `sku` | string | SKU, part number, item number, or model |
| `price` | string | Price (with currency symbol) |
| `category` | string | Category path from breadcrumbs |
| `description` | string | Product description |
| `image_count` | integer | Number of images extracted |
| `images` | array | Array of image URLs |

## Universal Detection

The endpoint auto-detects product pages via URL patterns that work across sites:

**Product page patterns:**
- `/product/`, `/item/`, `/part/`, `/detail/`, `/sku/`
- `/catalog/`, `/model/`, `/equipment/`
- `?product=`, `?item=`, `?id=`, `?sku=`, `?part=`

**Category page patterns:**
- `/category/`, `/browse/`, `/shop/`, `/section/`, `/type/`
- `?search=`, `?page=`, `&page=`, `page=`

These patterns work across different website structures because they're generic.

## Field Extraction Heuristics

Field extraction uses intelligent detection:

**Name:** Looks for `<h1>`, `<h2>`, or elements with class containing "title" or "name"

**SKU:** Regex patterns for common labels:
- "Part No.", "Part Number", "Part #"
- "SKU", "Item No.", "Item #"
- "Model", "Code"

**Price:** Looks for `$`, currency symbols, and patterns like "99.99 USD"

**Description:** Searches for meta description tags, then first paragraph `<p>` of suitable length

**Category:** Finds breadcrumb navigation elements or category links

**Images:** Extracts from `src`, `data-src`, `data-lazy-src`, `data-image` attributes; filters out logos/icons

## Examples

### E-commerce Site (partshotlines.com)

```json
{
  "seed_url": "https://www.partshotlines.com",
  "max_products": 1000,
  "interact_with_menus": true,
  "output_format": "json"
}
```

### Electronics Retailer

```json
{
  "seed_url": "https://www.electronics-retailer.com",
  "max_products": 2000,
  "per_page_delay_ms": 300,
  "output_format": "csv"
}
```

### Machinery Equipment Catalog

```json
{
  "seed_url": "https://www.machinery-supplier.com",
  "max_products": 500,
  "interact_with_menus": true,
  "interact_with_pagination": true,
  "page_timeout_ms": 90000,
  "output_format": "json"
}
```

### With Webhook Notification

```json
{
  "seed_url": "https://www.example-catalog.com",
  "max_products": 5000,
  "webhook_url": "https://my-app.com/webhooks/discovery",
  "webhook_secret": "my-secret-key",
  "output_format": "json"
}
```

When complete, the webhook will be called with:
```json
{
  "event": "discovery.completed",
  "job_id": "disc-a1b2c3d4e5f6",
  "products_found": 5000,
  "pages_crawled": 250,
  "total_images": 12000,
  "result_url": "http://localhost:8001/api/discover/disc-a1b2c3d4e5f6/results"
}
```

## CSV Output

When `output_format: "csv"`:

```csv
url,name,sku,price,category,description,image_count,images
https://example.com/product/1,Widget A,WID-001,$29.99,Industrial > Widgets,High-quality widget...,3,https://example.com/img1.jpg | https://example.com/img2.jpg | ...
https://example.com/product/2,Widget B,WID-002,$39.99,Industrial > Widgets,Premium widget...,4,...
```

## NDJSON Output

When `output_format: "ndjson"`:

```ndjson
{"url": "...", "name": "...", "sku": "...", ...}
{"url": "...", "name": "...", "sku": "...", ...}
```

Useful for streaming and processing large result sets.

## Integration with Orchestrator

The endpoint uses the orchestrator's infrastructure:

- **Caching (L1/L2):** Results are cached; re-running the same seed_url uses cache
- **Domain Locking:** Rate limiting per domain (respects per_page_delay_ms)
- **Job Tracking:** Progress tracked in Redis; retrieve anytime
- **Monitoring:** Metrics available at `/api/monitor` dashboard
- **Crawl4AI:** Native crawling via Crawl4AI client (with JS execution, waiting, etc.)

## Testing

Use the included test script:

```bash
# Test partshotlines.com (default)
python test_discovery.py

# Test any other site
python test_discovery.py https://www.electronics-retailer.com
python test_discovery.py https://www.machinery-catalog.com
```

The script will:
1. Start a discovery job
2. Poll until completion
3. Retrieve and display results
4. Save full results to JSON file

## Performance Notes

- **Concurrency:** `max_concurrency` controls parallel page fetches (default 5)
- **Rate Limiting:** `per_page_delay_ms` adds delay between pages (be respectful)
- **Typical Speed:** ~100-200 products/minute depending on site complexity and delays
- **Large Sites:** For 5000+ products, expect 30+ minutes; use webhooks for notification

## Error Handling

If a discovery job fails:

```bash
curl http://localhost:8001/api/discover/disc-a1b2c3d4e5f6
```

Response will show:
```json
{
  "job_id": "disc-a1b2c3d4e5f6",
  "status": "failed",
  "error": "Connection timeout after 60s",
  "completed_at": "2026-05-15T14:32:00Z"
}
```

Check orchestrator logs for details.
