# Platform API Reference

This document is the team-facing reference for the public ingress service in `platform_api`.

Base URL for local Docker:

```text
http://localhost:8000
```

Interactive docs:

```text
http://localhost:8000/docs
```

OpenAPI JSON:

```text
http://localhost:8000/openapi.json
```

## Authentication

All endpoints require `X-API-Key` except:

- `GET /health`
- `GET /docs`
- `GET /openapi.json`
- `GET /redoc`

Admin endpoints require an admin API key. In local Docker, the compose fallback admin key is:

```text
change-me-in-env
```

Do not use that default in shared or deployed environments. Set `ADMIN_API_KEY` in `.env` and restart `platform-api`.

Create a normal API key for test calls:

```powershell
$adminKey = "change-me-in-env"
Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/admin/keys?quota=10000" `
  -Headers @{ "X-API-Key" = $adminKey }
```

Use the returned `api_key` value in `X-API-Key` for `/scrape`, `/crawl`, `/authenticate`, and `/enrich`.

## Common Headers

```text
X-API-Key: <api key>
Content-Type: application/json
```

## Common Status Codes

- `200`: Request completed successfully.
- `202`: Crawl job accepted and running in the background.
- `204`: Delete or release operation completed with no body.
- `401`: Missing or invalid API key.
- `403`: API key is valid but is not an admin key.
- `409`: Domain lock conflict. Another crawl job owns the domain.
- `422`: Request body validation failed.
- `430`: Quota or rate limit exceeded.
- `503`: Orchestrator or upstream extraction service unavailable.
- `504`: Orchestrator timeout.

## Health

`GET /health`

Purpose: Confirm the public API process is alive.

Example:

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/health"
```

Response:

```json
{
  "status": "ok",
  "service": "platform-api"
}
```

## Scrape

`POST /scrape`

Purpose: Fetch one URL and return extracted document content. The request is forwarded to the orchestrator, which calls Firecrawl and optionally the browser service.

Request fields:

- `url`: Required target URL.
- `formats`: Optional extraction formats. Common values are `markdown`, `html`, and `json`.
- `schema`: Optional JSON extraction schema. This maps to Firecrawl extract mode.
- `session_html`: Optional pre-rendered HTML for conversion without fetching the URL.
- `actions`: Optional browser actions for interactive pages.
- `headed_browser`: Optional boolean. When `true`, browser-service launches a non-headless Chromium instance for this request.
- `stealth`: Optional boolean. When `true`, browser-service applies Playwright stealth patches and a more realistic browser context.
- `cache_mode`: Optional cache behavior. Values: `normal`, `cache_only`, `skip_l1`, `skip_l2`, `skip_all`.
- `timeout_ms`: Optional timeout in milliseconds. Default is `30000`.

Local headed browser note: Docker containers cannot show a visible Chromium window unless Docker is configured with an X server/display. To watch the browser on your Windows desktop, run `browser-service` on the host machine and point the orchestrator to it, or keep Docker mode with `headed_browser=false` and `stealth=true`.

Browser action fields:

- `type`: `click`, `scroll`, `type`, `wait`, `js_eval`, or `screenshot`.
- `selector`: CSS/XPath selector for a single target.
- `selectors`: Ordered fallback selectors. The first visible match is used.
- `text`: Optional Playwright `has_text` filter for `click`, `type`, or selector-based `wait`.
- `optional`: If `true`, selector failures are ignored.
- `expect_navigation`: If `true`, the click waits for navigation.
- `wait_until`: Navigation wait state. Default is `domcontentloaded`.
- `timeout_ms`: Timeout for the action.

Example: scrape markdown from the Nissan Altima catalog page.

```powershell
$apiKey = "<api key>"
$body = @{
  url = "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas"
  formats = @("markdown")
  cache_mode = "normal"
  timeout_ms = 60000
} | ConvertTo-Json -Depth 20

Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/scrape" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

Response shape:

```json
{
  "status": "ok",
  "document": {
    "markdown": "extracted markdown or null",
    "html": "extracted html or null",
    "json_data": null,
    "source_url": "https://example.com",
    "fetched_at": "2026-05-12T12:00:00+00:00",
    "cached": false,
    "cache_tier": null
  }
}
```

Example: scrape a subcategory and parse part details from markdown.

```json
{
  "url": "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas/accessories--decals-and-emblems",
  "formats": ["markdown"],
  "headed_browser": true,
  "stealth": true,
  "cache_mode": "normal",
  "timeout_ms": 60000
}
```

The `Decals & Emblems` page contains product rows such as:

```json
{
  "name": "Deck Lid Emblem",
  "part_number": "84890-9HF0A",
  "brand": "Nissan",
  "category": "Emblem",
  "description": "Emblem.",
  "msrp": "$84.49",
  "price": "$56.18",
  "url": "https://nissan.oempartsonline.com/oem-parts/nissan-deck-lid-emblem-848909hf0a"
}
```

## Crawl

`POST /crawl`

Purpose: Discover pages from a seed URL, create a background crawl job, and scrape the discovered pages.

Request fields:

- `seed_url`: Required crawl starting URL.
- `include_paths`: Optional allow-list for URLs or paths. Supports wildcard-style patterns.
- `exclude_paths`: Optional deny-list for URLs or paths. Supports wildcard-style patterns.
- `per_domain_delay_ms`: Delay between page processing steps. Default is `1000`.
- `max_pages`: Maximum number of pages to include in the job. Default is `100`.
- `max_concurrency`: Requested crawl concurrency. Current orchestrator processing is sequential per job.
- `cache_mode`: Cache behavior. Values: `normal`, `cache_only`, `skip_l1`, `skip_l2`, `skip_all`.

Example: crawl 2025 Nissan Altima pages.

```powershell
$apiKey = "<api key>"
$body = @{
  seed_url = "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas"
  include_paths = @(
    "/v-2025-nissan-altima--sl--2-5l-l4-gas",
    "/v-2025-nissan-altima--sl--2-5l-l4-gas/*"
  )
  exclude_paths = @("/cart*", "/checkout*", "/account*", "/login*", "/register*")
  per_domain_delay_ms = 1500
  max_pages = 200
  max_concurrency = 1
  cache_mode = "normal"
} | ConvertTo-Json -Depth 20

Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/crawl" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

Start response:

```json
{
  "status": "accepted",
  "job_id": "c2a9cd42-66d4-4eb3-b509-4fa9e9576178"
}
```

`GET /crawl/{job_id}`

Purpose: Poll crawl status and retrieve the final page list.

Example:

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/crawl/c2a9cd42-66d4-4eb3-b509-4fa9e9576178" `
  -Headers @{ "X-API-Key" = $apiKey }
```

Response shape:

```json
{
  "job": {
    "job_id": "c2a9cd42-66d4-4eb3-b509-4fa9e9576178",
    "seed_url": "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas",
    "status": "completed",
    "total_pages": 200,
    "completed_pages": 200,
    "failed_pages": 0,
    "pages": ["https://..."],
    "created_at": "2026-05-12T12:24:02.707094+00:00",
    "updated_at": "2026-05-12T12:44:25.479778+00:00",
    "error": null
  }
}
```

`DELETE /crawl/{job_id}`

Purpose: Cancel a crawl job and release its domain lock.

Example:

```powershell
Invoke-WebRequest `
  -Method Delete `
  -Uri "http://localhost:8000/crawl/<job_id>" `
  -Headers @{ "X-API-Key" = $apiKey }
```

## Authenticate

`POST /authenticate`

Purpose: Use the browser service to perform a generic login flow and store a reusable token for a site.

Request fields:

- `site`: Login or target site URL.
- `credentials`: String map for credentials. Common keys are `username`, `email`, and `password`.

Example:

```json
{
  "site": "https://example.com",
  "credentials": {
    "username": "demo",
    "password": "demo"
  }
}
```

Response:

```json
{
  "status": "ok",
  "site": "https://example.com",
  "message": "Authentication successful"
}
```

Notes:

- The current browser login behavior is heuristic.
- Real OEM or dealer sites may need site-specific action support.
- Failures return `502` with an authentication refresh error.

## Enrich

`POST /enrich`

Purpose: Send content to an LLM provider for transformation or extraction.

Request fields:

- `content`: Input text.
- `prompt`: Instruction for the LLM.
- `provider`: Provider name. Default is `anthropic`.
- `model`: Model identifier.
- `version`: Cache key version. Default is `1`.
- `cache_mode`: Cache behavior.

Example:

```json
{
  "content": "Deck Lid Emblem MSRP $84.49 price $56.18",
  "prompt": "Extract part name, MSRP, and price as JSON.",
  "provider": "openai",
  "model": "gpt-4o-mini",
  "version": "1",
  "cache_mode": "normal"
}
```

Response:

```json
{
  "result": "{\"name\":\"Deck Lid Emblem\",\"msrp\":\"$84.49\",\"price\":\"$56.18\"}",
  "provider": "openai",
  "model": "gpt-4o-mini",
  "cached": false
}
```

Local requirement:

- Set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in `.env` before using `/enrich`.
- Without a provider key, `/enrich` returns a provider connection or authentication error.

## Admin Endpoints

Admin endpoints require an API key listed in `ADMIN_API_KEYS`.

`POST /admin/keys?quota=<number>`

Purpose: Create a user API key with a request quota.

Response:

```json
{
  "api_key": "generated-key",
  "quota": 10000
}
```

`GET /admin/keys/{api_key}/usage`

Purpose: Inspect quota usage for a generated key.

Response:

```json
{
  "api_key": "generated-key",
  "used": 15,
  "limit": 10000,
  "remaining": 9985
}
```

`DELETE /admin/keys/{api_key}`

Purpose: Revoke a generated API key.

Success response: `204 No Content`.

`POST /admin/locks/{domain}/release`

Purpose: Force-release a domain crawl lock when a job was cancelled, deleted, or became stale.

Example:

```powershell
Invoke-WebRequest `
  -Method Post `
  -Uri "http://localhost:8000/admin/locks/nissan.oempartsonline.com/release" `
  -Headers @{ "X-API-Key" = $adminKey }
```

Success response: `204 No Content`.

## Recommended OEM Parts Extraction Workflow

For category and subcategory pages:

1. Start with `/crawl` for the vehicle root.
2. Filter the resulting `pages` array to subcategory URLs, such as `accessories--decals-and-emblems`.
3. Call `/scrape` for each subcategory with `formats: ["markdown"]`.
4. Parse product rows from markdown into:

```json
{
  "vehicle": "2025 Nissan Altima SL 2.5L L4 Gas",
  "subcategory": "Decals & Emblems",
  "source_url": "https://...",
  "parts": [
    {
      "name": "Deck Lid Emblem",
      "part_number": "84890-9HF0A",
      "brand": "Nissan",
      "category": "Emblem",
      "description": "Emblem.",
      "msrp": "$84.49",
      "price": "$56.18",
      "url": "https://nissan.oempartsonline.com/oem-parts/nissan-deck-lid-emblem-848909hf0a"
    }
  ]
}
```

For production extraction, prefer a dedicated parser for known OEM page templates. Use `/enrich` only when LLM-based cleanup is required and provider keys are configured.
