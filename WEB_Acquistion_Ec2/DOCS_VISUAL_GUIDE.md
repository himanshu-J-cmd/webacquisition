# Visual Guide: Using the Swagger UI Docs Interface

This guide shows you **exactly where to click** in the Swagger UI with screenshots descriptions.

## Part 1: Opening the Docs Interface

### Step 1: Start the Platform

```bash
cd "Agentic Web Acquisition"
docker-compose up -d
```

### Step 2: Open Browser

**URL:** `http://localhost:8001/docs`

You see:

```
╔═══════════════════════════════════════════════════════════════╗
║  Scraping Platform Orchestrator                         v2.1  ║
║                                                                 ║
║  Universal Web Scraping & Data Extraction Platform            ║
║                                                                 ║
║  Features:                                                     ║
║  ✅ Universal Discovery — Auto-detect products on any site    ║
║  ✅ Dynamic Content — JavaScript rendering, menu interaction  ║
║  ✅ Batch Processing — Crawl 1000s of URLs concurrently      ║
║  ✅ Streaming Results — NDJSON streaming for large jobs      ║
║  ✅ Webhooks — Notifications when jobs complete              ║
║  ✅ Caching — L1 (local) and L2 (S3) result caching          ║
║                                                                 ║
╚═══════════════════════════════════════════════════════════════╝

───────────────────────────────────────────────────────────────

SECTIONS:

[+] discovery          🔍 Universal site discovery & product extraction
    [+] POST /api/discover
    [+] GET /api/discover/{job_id}
    [+] GET /api/discover/{job_id}/results

[+] scrape             Extract content from a single URL
    [+] POST /api/scrape

[+] crawl              Crawl a website following internal links
    [+] POST /api/crawl
    [+] GET /api/crawl/{job_id}

[+] crawl-v2.1         Advanced crawling with webhooks, streaming
    ...

[+] authenticate       Session management and cookie handling
    ...

[+] enrich             LLM-based data enrichment
    ...

[+] schema             Schema generation and validation
    ...

[+] monitor            Job tracking and health monitoring
    ...
```

---

## Part 2: Step-by-Step Discovery Crawl

### Step 1: Expand Discovery Section

**Click:** The **[+] discovery** button

```
[+] discovery          🔍 Universal site discovery & product extraction
↓
[−] discovery          🔍 Universal site discovery & product extraction
    ├── POST /api/discover
    │   (Start discovering products on any website)
    │
    ├── GET /api/discover/{job_id}
    │   (Get job status and progress)
    │
    └── GET /api/discover/{job_id}/results
        (Retrieve discovered products)
```

### Step 2: Click POST /api/discover

**Click:** The blue **POST /api/discover** bar

```
┌──────────────────────────────────────────────────────────────┐
│ POST /api/discover                          [Try It Out]     │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Start discovering products on any website.                   │
│                                                                │
│ This endpoint intelligently crawls a seed URL, discovers      │
│ category/product pages, and extracts structured data         │
│ (name, SKU, price, images, category, description).           │
│                                                                │
│ Works for:                                                    │
│ • E-commerce sites (Amazon, eBay-like)                       │
│ • Parts/components catalogs                                  │
│ • Equipment listings                                         │
│ • 1000s of different websites (not site-specific)           │
│                                                                │
│ Request Parameters:                                          │
│ • seed_url: Website to crawl (required)                     │
│ • output_format: "json", "csv", or "ndjson"               │
│ • max_products: Maximum products to extract                │
│ • interact_with_menus: Click dropdowns (true/false)        │
│ • interact_with_pagination: Click "Next" buttons            │
│ • page_timeout_ms: Page load timeout in milliseconds       │
│ • per_page_delay_ms: Delay between page crawls             │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 3: Click "Try It Out"

**Click:** The blue **[Try It Out]** button

The form becomes editable:

```
┌──────────────────────────────────────────────────────────────┐
│ REQUEST BODY                              [Cancel]  [Execute]│
├──────────────────────────────────────────────────────────────┤
│                                                                │
│  {                                                            │
│    "seed_url": "https://www.partshotlines.com",             │
│    "output_format": "json",                                  │
│    "max_products": 500,                                     │
│    "interact_with_menus": true,                             │
│    "interact_with_pagination": false,                       │
│    "page_timeout_ms": 60000,                                │
│    "per_page_delay_ms": 200,                                │
│    "webhook_url": null,                                     │
│    "webhook_secret": null,                                  │
│    "max_concurrency": 5                                     │
│  }                                                            │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 4: Edit the JSON

**Change the `seed_url`** to your target website:

**Before:**
```json
"seed_url": "https://www.partshotlines.com"
```

**After (Example: Auto Parts):**
```json
"seed_url": "https://www.autoparts-retailer.com"
```

**Or adjust other parameters:**

```json
{
  "seed_url": "https://www.autoparts-retailer.com",
  "output_format": "json",
  "max_products": 1000,           // ← Increase for bigger crawl
  "interact_with_menus": true,    // ← Click dropdowns
  "interact_with_pagination": false,
  "page_timeout_ms": 60000,       // ← 60 sec timeout
  "per_page_delay_ms": 500,       // ← 500ms delay between pages
  "max_concurrency": 3            // ← 3 parallel crawls
}
```

### Step 5: Click "Execute"

**Click:** The blue **[Execute]** button

The request is sent to the API.

**Result appears below:**

```
┌──────────────────────────────────────────────────────────────┐
│ RESPONSES                                                     │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Code: 202                                                    │
│ Description: Accepted                                        │
│                                                                │
│ {                                                            │
│   "job_id": "disc-a1b2c3d4e5f6",                            │
│   "status": "queued",                                        │
│   "seed_url": "https://www.autoparts-retailer.com",        │
│   "message": "Discovery started. Poll for results."         │
│ }                                                            │
│                                                                │
└──────────────────────────────────────────────────────────────┘

Copy job_id: disc-a1b2c3d4e5f6
```

**IMPORTANT:** Copy the `job_id` to your clipboard or notepad.

---

## Part 3: Check Progress

### Step 1: Click GET /api/discover/{job_id}

**Scroll down** in the discovery section.

**Click:** The green **GET /api/discover/{job_id}** bar

```
┌──────────────────────────────────────────────────────────────┐
│ GET /api/discover/{job_id}                [Try It Out]       │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Get the current status of a discovery job (job_id).          │
│                                                                │
│ This endpoint returns:                                       │
│ • Current status (running, completed, failed, etc.)         │
│ • Number of products found so far                           │
│ • Number of pages crawled                                   │
│ • Total images discovered                                   │
│                                                                │
│ Parameters:                                                  │
│ • job_id: The job ID from POST /api/discover               │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 2: Click "Try It Out"

**Click:** The blue **[Try It Out]** button

A parameter field appears:

```
┌──────────────────────────────────────────────────────────────┐
│ PARAMETERS                                [Cancel]  [Execute]│
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ job_id*  [text input field]                                 │
│          (required)                                          │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 3: Paste the Job ID

**Click** the text input field and **paste** your job_id:

```
job_id: disc-a1b2c3d4e5f6
```

### Step 4: Click "Execute"

**Click:** The blue **[Execute]** button

**Response appears:**

```
┌──────────────────────────────────────────────────────────────┐
│ RESPONSES                                                     │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Code: 200                                                    │
│ Description: OK                                              │
│                                                                │
│ {                                                            │
│   "job_id": "disc-a1b2c3d4e5f6",                            │
│   "status": "running",                                       │
│   "seed_url": "https://www.autoparts-retailer.com",        │
│   "products_found": 127,                                    │
│   "pages_crawled": 31,                                      │
│   "total_images": 445,                                      │
│   "created_at": "2026-05-15T14:30:00Z",                    │
│   "updated_at": "2026-05-15T14:32:15Z"                     │
│ }                                                            │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

**Status is still "running"** — it's crawling.

### Step 5: Repeat Every 30 Seconds

**Keep clicking "Execute"** to check progress.

Watch `products_found` and `pages_crawled` increase:

- First check: `products_found: 127`, `pages_crawled: 31`
- Second check (30 sec later): `products_found: 247`, `pages_crawled: 62`
- Third check (60 sec later): `products_found: 389`, `pages_crawled: 98`
- ...eventually: `"status": "completed"`

**When you see:**
```json
"status": "completed"
```

Proceed to Step Part 4.

---

## Part 4: Get Results

### Step 1: Click GET /api/discover/{job_id}/results

**Scroll down** in the discovery section.

**Click:** The green **GET /api/discover/{job_id}/results** bar

```
┌──────────────────────────────────────────────────────────────┐
│ GET /api/discover/{job_id}/results        [Try It Out]       │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Retrieve the discovered products (in requested format).     │
│                                                                │
│ Returns:                                                     │
│ • Array of extracted products                               │
│ • Each product with: url, name, sku, price, category,      │
│   description, images, image_count                          │
│ • Format: JSON, CSV, or NDJSON (per request)               │
│                                                                │
│ Parameters:                                                  │
│ • job_id: The job ID from POST /api/discover               │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 2: Click "Try It Out"

### Step 3: Paste Job ID

**Click** the text field and paste:

```
job_id: disc-a1b2c3d4e5f6
```

### Step 4: Click "Execute"

**Response (JSON array of products):**

```
┌──────────────────────────────────────────────────────────────┐
│ RESPONSES                                                     │
├──────────────────────────────────────────────────────────────┤
│                                                                │
│ Code: 200                                                    │
│ Description: OK                                              │
│                                                                │
│ {                                                            │
│   "format": "json",                                          │
│   "count": 1847,                                            │
│   "products": [                                              │
│     {                                                        │
│       "url": "https://www.autoparts-retailer.com/prod/1",  │
│       "name": "Bosch Alternator Alt-500",                  │
│       "sku": "ALT-500-OEM",                                │
│       "price": "$189.99",                                  │
│       "category": "Electrical > Alternators > Bosch",      │
│       "description": "High-output alternator...",          │
│       "image_count": 4,                                    │
│       "images": [                                          │
│         "https://.../img/alt-500-1.jpg",                 │
│         "https://.../img/alt-500-2.jpg",                 │
│         "https://.../img/alt-500-3.jpg",                 │
│         "https://.../img/alt-500-4.jpg"                  │
│       ]                                                    │
│     },                                                      │
│     {                                                        │
│       "url": "https://www.autoparts-retailer.com/prod/2",  │
│       "name": "Denso Starter Motor STR-205",              │
│       "sku": "STR-205-OEM",                               │
│       "price": "$249.99",                                 │
│       ...                                                  │
│     },                                                      │
│     ...                                                     │
│   ]                                                          │
│ }                                                            │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```

### Step 5: Save the Results

**Option A: Copy & Paste**
1. Click on the JSON response
2. Select all (Ctrl+A)
3. Copy (Ctrl+C)
4. Open text editor
5. Paste (Ctrl+V)
6. Save as `products.json`

**Option B: Use cURL**

Swagger UI shows the equivalent cURL command:

```bash
curl -X GET "http://localhost:8001/api/discover/disc-a1b2c3d4e5f6/results" \
  -H "accept: application/json"
```

Use this to download results:

```bash
curl -X GET "http://localhost:8001/api/discover/disc-a1b2c3d4e5f6/results" \
  -H "accept: application/json" > products.json
```

---

## Part 5: Single URL Extraction (Bonus)

### If You Want to Extract ONE Product Page:

**Click:** The **[+] scrape** section

**Click:** The blue **POST /api/scrape** bar

**Click:** **[Try It Out]**

**Fill in:**
```json
{
  "url": "https://www.autoparts-retailer.com/product/alternator-001",
  "formats": ["markdown", "json"],
  "schema": {
    "type": "object",
    "properties": {
      "name": {"type": "string"},
      "price": {"type": "number"},
      "sku": {"type": "string"},
      "warranty_years": {"type": "integer"}
    }
  }
}
```

**Click:** **[Execute]**

**Instant response** with extracted data:

```json
{
  "status": "ok",
  "document": {
    "markdown": "# Bosch Alternator Alt-500\n\n...",
    "json_data": {
      "name": "Bosch Alternator Alt-500",
      "price": 189.99,
      "sku": "ALT-500-OEM",
      "warranty_years": 5
    }
  }
}
```

---

## Summary of UI Flow

```
1. Open http://localhost:8001/docs
   ↓
2. Click [+] discovery → POST /api/discover
   ↓
3. Click [Try It Out] → Edit JSON → [Execute]
   ↓
4. Copy job_id from response
   ↓
5. Click GET /api/discover/{job_id}
   ↓
6. Click [Try It Out] → Paste job_id → [Execute]
   ↓
7. REPEAT STEP 6 until status: "completed"
   ↓
8. Click GET /api/discover/{job_id}/results
   ↓
9. Click [Try It Out] → Paste job_id → [Execute]
   ↓
10. Copy JSON response → Save as products.json
```

---

## Quick Reference: Common Buttons

| Button | What It Does |
|--------|-------------|
| **[+] section** | Expand/collapse section |
| **[Try It Out]** | Make form editable |
| **[Cancel]** | Revert changes |
| **[Execute]** | Send request to API |
| **[cURL]** | Show cURL command |
| **Schema** | Show data structure |

---

**You're ready! Open http://localhost:8001/docs and start crawling. 🚀**
