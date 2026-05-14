# Docker KT Runbook

This runbook explains how to run the scraping platform microservices locally with Docker Compose and how to verify the public `platform-api`.

## What The Stack Runs

Public ingress:

- `platform-api`: FastAPI public API on `localhost:8000`.

Internal application services:

- `orchestrator`: Coordinates scraping, crawling, cache, domain locks, and LLM enrichment.
- `browser-service`: Playwright browser automation for rendering, actions, and login flows.
- `egress-proxy`: MITM proxy used by browser-service for outbound traffic control.

Internal dependencies:

- `redis`: API keys, quota, crawl jobs, domain locks, cache metadata.
- `firecrawl`: Upstream extraction engine.
- `firecrawl-playwright`: Firecrawl's Playwright scrape service.
- `rabbitmq`: Firecrawl queue dependency.
- `nuq-postgres`: Firecrawl queue/database dependency.

Published local ports:

- `8000`: Platform API and Swagger docs.
- `8080`: Egress proxy.

Most other services are only reachable inside Docker networks.

## Prerequisites

Install and start:

- Docker Desktop
- Docker Compose v2
- PowerShell

Verify Docker:

```powershell
docker --version
docker compose version
```

## Project Directory

Run commands from:

```powershell
cd "C:\Users\poojitham\Desktop\companyproject1\ld-service-web-data-acquisition\WEB_Acquistion_Ec2"
```

## Environment Setup

Create a local `.env` file when needed:

```powershell
Copy-Item .env.example .env
```

Recommended local values:

```text
ADMIN_API_KEY=<set-a-local-admin-key>
OPENAI_API_KEY=<optional-for-enrich>
ANTHROPIC_API_KEY=<optional-for-enrich>
```

Notes:

- If `ADMIN_API_KEY` is not set, compose falls back to `change-me-in-env`.
- The fallback is for local development only.
- `/enrich` requires `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`.

## Start The Full Stack

First run, or after Dockerfile changes:

```powershell
docker compose up -d --build
```

Normal start:

```powershell
docker compose up -d
```

Check status:

```powershell
docker compose ps
```

Expected result:

- `browser-service` is `Up`.
- `egress-proxy` is `Up`.
- `firecrawl` is `Up`.
- `firecrawl-playwright` is `Up`.
- `nuq-postgres` is `Up`.
- `orchestrator` is `Up`.
- `platform-api` is `Up`.
- `rabbitmq` is `Up`.
- `redis` is `Up`.

## Verify The API

Swagger:

```powershell
Start-Process "http://localhost:8000/docs"
```

Health:

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/health"
```

Expected response:

```json
{
  "status": "ok",
  "service": "platform-api"
}
```

OpenAPI:

```powershell
Invoke-WebRequest -Uri "http://localhost:8000/openapi.json"
```

## Create A Test API Key

Set the admin key:

```powershell
$adminKey = "change-me-in-env"
```

Create a user key:

```powershell
$created = Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/admin/keys?quota=10000" `
  -Headers @{ "X-API-Key" = $adminKey }

$apiKey = $created.api_key
$apiKey
```

Use `$apiKey` for all protected API calls.

## Smoke Test Scrape

```powershell
$body = @{
  url = "https://example.com"
  formats = @("markdown")
  cache_mode = "normal"
  timeout_ms = 30000
} | ConvertTo-Json -Depth 20

Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/scrape" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

Expected:

- HTTP `200`
- `status` is `ok`
- `document.markdown` contains Example Domain text

## Smoke Test OEM Site Scrape

```powershell
$body = @{
  url = "https://nissan.oempartsonline.com/"
  formats = @("markdown")
  cache_mode = "skip_all"
  timeout_ms = 60000
} | ConvertTo-Json -Depth 20

Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/scrape" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

Expected:

- HTTP `200`
- Markdown includes Nissan OEM Parts Online content

## Smoke Test Crawl

Start a crawl:

```powershell
$body = @{
  seed_url = "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas"
  include_paths = @(
    "/v-2025-nissan-altima--sl--2-5l-l4-gas",
    "/v-2025-nissan-altima--sl--2-5l-l4-gas/*"
  )
  exclude_paths = @("/cart*", "/checkout*", "/account*", "/login*", "/register*")
  per_domain_delay_ms = 1500
  max_pages = 20
  max_concurrency = 1
  cache_mode = "normal"
} | ConvertTo-Json -Depth 20

$crawl = Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/crawl" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body

$crawl
```

Poll the job:

```powershell
$jobId = $crawl.job_id

Invoke-RestMethod `
  -Uri "http://localhost:8000/crawl/$jobId" `
  -Headers @{ "X-API-Key" = $apiKey }
```

Expected final state:

- `job.status` is `completed`
- `job.completed_pages` equals `job.total_pages`
- `job.failed_pages` is `0`

## Extract Parts From A Subcategory

Scrape a subcategory:

```powershell
$body = @{
  url = "https://nissan.oempartsonline.com/v-2025-nissan-altima--sl--2-5l-l4-gas/accessories--decals-and-emblems"
  formats = @("markdown")
  cache_mode = "normal"
  timeout_ms = 60000
} | ConvertTo-Json -Depth 20

$result = Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8000/scrape" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body

$result.document.markdown
```

The page contains part rows that can be parsed into:

```json
{
  "subcategory": "Decals & Emblems",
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

KT note:

- Crawling discovers subcategory URLs.
- Scraping returns the full page content.
- A template parser should convert OEM category markdown into structured `parts[]`.
- LLM enrichment can help normalize output, but deterministic parsing is safer for stable OEM templates.

## Logs

All services:

```powershell
docker compose logs --tail 100
```

Platform API:

```powershell
docker compose logs --tail 100 platform-api
```

Orchestrator:

```powershell
docker compose logs --tail 100 orchestrator
```

Firecrawl:

```powershell
docker compose logs --tail 100 firecrawl
```

Follow logs:

```powershell
docker compose logs -f platform-api orchestrator firecrawl
```

## Rebuild One Service

After changing code in `platform_api`:

```powershell
docker compose up -d --build platform-api
```

After changing code in `orchestrator`:

```powershell
docker compose up -d --build orchestrator platform-api
```

After changing browser service code:

```powershell
docker compose up -d --build browser-service orchestrator platform-api
```

## Stop Services

Stop but keep volumes:

```powershell
docker compose down
```

Stop and delete Redis/cache volumes:

```powershell
docker compose down -v
```

Use `down -v` only when it is okay to lose local API keys, quota usage, crawl jobs, locks, and cache data.

## Useful Admin Operations

Check quota usage:

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/admin/keys/$apiKey/usage" `
  -Headers @{ "X-API-Key" = $adminKey }
```

Release stale domain lock:

```powershell
Invoke-WebRequest `
  -Method Post `
  -Uri "http://localhost:8000/admin/locks/nissan.oempartsonline.com/release" `
  -Headers @{ "X-API-Key" = $adminKey }
```

Revoke a key:

```powershell
Invoke-WebRequest `
  -Method Delete `
  -Uri "http://localhost:8000/admin/keys/$apiKey" `
  -Headers @{ "X-API-Key" = $adminKey }
```

## Troubleshooting

Problem: `localhost:8000/docs` does not load.

Check:

```powershell
docker compose ps
docker compose logs --tail 100 platform-api
```

Likely causes:

- `platform-api` is restarting.
- Port `8000` is already in use.
- `orchestrator` dependency is not reachable.

Problem: admin key returns invalid API key.

Check:

- `ADMIN_API_KEYS` is configured correctly.
- Restart `platform-api` after changing `ADMIN_API_KEY`.
- Local fallback key is `change-me-in-env` only when no env override is set.

Problem: crawl returns `409 Domain locked`.

Check job:

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/crawl/<holder_job_id>" `
  -Headers @{ "X-API-Key" = $apiKey }
```

If the job is missing or stale, release the lock:

```powershell
Invoke-WebRequest `
  -Method Post `
  -Uri "http://localhost:8000/admin/locks/<domain>/release" `
  -Headers @{ "X-API-Key" = $adminKey }
```

Problem: `/enrich` returns provider errors.

Fix:

- Set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`.
- Restart `orchestrator`.

Problem: Firecrawl restarts or cannot scrape.

Check:

```powershell
docker compose logs --tail 150 firecrawl
docker compose logs --tail 150 firecrawl-playwright
docker compose logs --tail 150 rabbitmq
docker compose logs --tail 150 nuq-postgres
```

Important compose details:

- Firecrawl uses `ghcr.io/firecrawl/firecrawl:latest`.
- Firecrawl Playwright uses `ghcr.io/firecrawl/playwright-service:latest`.
- `PLAYWRIGHT_MICROSERVICE_URL` must point to `http://firecrawl-playwright:3000/scrape`.
- `firecrawl-playwright` must set `PORT=3000`.
- `nuq-postgres` and `rabbitmq` must be running.

Problem: browser service gets certificate errors.

Context:

- Browser traffic goes through `egress-proxy`.
- The browser context is configured with `ignore_https_errors=True` for local proxy compatibility.

Check:

```powershell
docker compose logs --tail 100 browser-service
docker compose logs --tail 100 egress-proxy
```

## KT Walkthrough Agenda

Use this flow for a team knowledge-transfer session:

1. Explain the service topology and Docker networks.
2. Start the stack with `docker compose up -d --build`.
3. Open Swagger at `http://localhost:8000/docs`.
4. Create an API key through `/admin/keys`.
5. Run `/health`.
6. Run `/scrape` for `https://example.com`.
7. Run `/scrape` for `https://nissan.oempartsonline.com/`.
8. Run `/crawl` for a Nissan vehicle URL.
9. Show how `/crawl/{job_id}` reports status and pages.
10. Scrape a subcategory, such as `accessories--decals-and-emblems`, and show product rows.
11. Review logs for `platform-api`, `orchestrator`, and `firecrawl`.
12. Demonstrate stale domain lock release.
13. Stop services with `docker compose down`.

## Current Local Validation Snapshot

The stack has been validated locally with:

- `GET /health`: `200`
- `GET /docs`: `200`
- `GET /openapi.json`: `200`
- `POST /admin/keys`: `200`
- `POST /scrape` against `https://example.com`: `200`
- `POST /scrape` against `https://nissan.oempartsonline.com/`: `200`
- `POST /crawl` for Nissan homepage, 10 pages: completed with `0` failures
- `POST /crawl` for 2025 Nissan Altima, 200 pages: completed with `0` failures
- `POST /authenticate` against `https://example.com`: `200`

`/enrich` was not fully validated without provider API keys.
