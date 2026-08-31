This document describes the v.2 architecture that replaces Firecrawl (AGPL-3.0) with Crawl4AI (Apache-2.0) plus Playwright, with crawl orchestration moved in-house to the Orchestrator service.

**Version**: 2.0  
**Status**: Implementation complete  
**Backend**: Crawl4AI (Apache-2.0)  
**License**: Proprietary, with Crawl4AI Apache-2.0 compliance

---

## Key Changes from v.1

### 1. Backend Replacement
- **v.1**: Firecrawl (AGPL-3.0) running as separate ECS service
- **v.2**: Crawl4AI (Apache-2.0) running as separate ECS service
- **Impact**: Licensing posture simplified; AGPL §13 concerns eliminated

### 2. Crawl Orchestration
- **v.1**: Firecrawl owned the crawl state machine (frontier, link discovery, resume)
- **v.2**: Orchestrator owns the crawl state machine; Crawl4AI is a per-page fetch-and-extract primitive
- **Impact**: Frontier and resume state now in-platform (DynamoDB); full observability of per-page retries

### 3. HTML Conversion
- **v.1**: Firecrawl provided HTML→markdown/JSON conversion for both direct scrapes and Browser Service output
- **v.2**: Pluggable HTML converter backend (Crawl4AI, trafilatura, readability); selectable per-request
- **Impact**: Flow B (action-heavy) can use lighter extractors if needed

### 4. Containment Boundary
- **v.1**: `firecrawl_client.py` (only file importing Firecrawl SDK)
- **v.2**: `crawl4ai_client.py` (only file importing Crawl4AI SDK)
- **Impact**: Same single point of contact; generalizes to any future backend

---

## Architecture: Five In-House Services + One Third-Party

### Unchanged Services

**Platform API** (port 8000, public ALB)
- Ingress point; authenticates clients, enforces quotas
- Delegates all work to Orchestrator
- Response shape is platform-native; clients never see Crawl4AI types

**Browser Service** (port 8002, internal)
- Playwright-based; owns persistent sessions, executes action sequences
- Renders SPAs, handles login flows, infinite scroll
- Outputs HTML; action surface is NOT delegated to Crawl4AI's bundled Playwright

**Egress Proxy** (port 8080, mitmproxy)
- Per-domain rate limiting (token bucket, Redis-backed)
- Detects 429s on every outbound request from Browser Service and Crawl4AI
- Returns HTTP 531 when domain is blocked (per platform status codes)

### Expanded Service

**Orchestrator** (port 8001, internal)
- **Previous**: Request routing, domain locking, L1/L2 cache lookup, retry/token-refresh, status mapping
- **New**: Crawl state machine (frontier, link discovery, pacing, resume)
- Owns the CrawlFrontier and manages per-page dispatch to Crawl4AI
- All crawl semantics preserved: serial fetch, per-domain delay, maxConcurrency=1, resume-on-retry

**Component breakdown**:
- `scrape.py` — routes single-page scrapes to Crawl4AI or Browser Service
- `crawl.py` — implements frontier-based crawl loop, link discovery, pacing
- `crawl4ai_client.py` — thin wrapper around Crawl4AI SDK (ONLY file importing it)
- `crawl_orchestrator.py` — CrawlFrontier: manages URL queue, filtering, deduplication
- `converters/base.py` — pluggable HTMLConverter (Crawl4AIConverter, TrafilaturaConverter, ReadabilityConverter)

### New Service

**Crawl4AI** (port 8000, internal, ECS Fargate)
- Apache-2.0 licensed upstream library (v0.8.0), deployed as container
- Single responsibility: fetch URL and extract markdown/HTML/JSON
- No public ingress; only Orchestrator can reach it via service discovery (crawl4ai.scraper.local:8000)
- Outbound requests pass through Egress Proxy (rate limiting, 429 detection)
- **Configuration:**
  - `MAX_CONCURRENT_TASKS=5` (default; concurrent pages)
  - `CRAWL4AI_CACHE_TYPE=sqlite` (local page cache)
  - `CRAWL4AI_HOOKS_ENABLED=false` (disabled by security default)
  - Shared memory: 1 GB (dev) / 3 GB (prod) — prevents browser memory exhaustion
- **Sizing:** Browser pool: 270 MB permanent + ~180 MB per active browser
  - 1 vCPU / 2 GB → 2–3 concurrent browsers (dev)
  - 2 vCPU / 4 GB → 5–6 concurrent browsers (prod)

---

## Request Flows (v.2)

### Flow A — Single-page scrape (no browser actions)
```
Client → Platform API → Orchestrator → L1 cache lookup → Crawl4AI Client → Crawl4AI → Egress Proxy → Target
```

### Flow A' — Multi-page crawl (new orchestration)
```
Client → Platform API → Orchestrator
  → Initialize frontier with seed URL
  → Pop URL from frontier → Crawl4AI Client → Crawl4AI → Egress Proxy → Target
  → Extract links from response → Enqueue to frontier (filtered, deduplicated)
  → Respect per-domain pacing (body.per_domain_delay_ms)
  → Resume on retry (L1 cache hit for already-fetched pages)
  → Hard-stop on 429 → HTTP 531
```

### Flow B — Action-heavy scrape (SPA, login)
```
Client → Platform API → Orchestrator → Browser Service → Egress Proxy → Target
  → Browser Service renders → HTML
  → Orchest → HTML Converter (Crawl4AI OR trafilatura OR readability)
  → NO outbound fetch from converter (HTML is pre-rendered)
  → ExtractedDocument
```

### Flow C — Enrichment (unchanged)
```
Client → Platform API → Orchestrator → L2 cache lookup → LLM Adapter → LLM Provider
```

---

## Crawl Frontier (New In-House Component)

Implements the multi-page crawl logic previously owned by Firecrawl.

**Responsibilities**:
1. **Initialization**: seed URL + include/exclude path filters + max_pages → frontier queue
2. **Link Discovery**: extract hrefs from page HTML, filter by path rules, deduplicate against visited set
3. **Pacing**: honor per_domain_delay_ms, enforce maxConcurrency=1
4. **Resume**: frontier state survives job failure; resubmitted jobs resume from where they left off (via L1 cache lookups)
5. **Hard-stop**: on any observed 429, mark job halted and stop dequeuing

**Storage**: Redis (via JobStore's `set_frontier` / `get_frontier` methods)  
**State**: `{ visited: Set, frontier: [URL], discovered: int, max_pages: int, include_paths, exclude_paths }`

---

## Platform Types (Unchanged)

```python
ScrapeRequest {
  url: str,
  formats: ["markdown", "html", "json"],  # requested output formats
  schema_?: dict,                           # optional JSON schema for structured extraction
  session_html?: str,                       # pre-rendered HTML (Flow B)
  actions?: [BrowserAction],               # browser action sequence (if needed)
  cache_mode: CacheMode,                   # normal, cache_only, skip_l1, skip_l2, skip_all
  timeout_ms: int
}

CrawlRequest {
  seed_url: str,
  include_paths?: [str],                   # regex patterns; URLs must match at least one
  exclude_paths?: [str],                   # regex patterns; URLs must not match any
  per_domain_delay_ms: int,                # delay between page fetches
  max_pages: int,                          # frontier max size
  max_concurrency: int                     # always 1 in v.2 (serial fetches only)
}

ExtractedDocument {
  markdown?: str,
  html?: str,
  json_data?: dict,
  source_url: str,
  fetched_at: str,
  cached: bool,
  cache_tier?: str                         # "L1" or "L2" if hit
}
```

---

## HTML Converter Backend (Pluggable)

Selector at `orchestrator.converters.base.get_converter(backend_name)` returns:

- **Crawl4AIConverter**: Uses Crawl4AI's extraction engine (full-featured, slower)
- **TrafilaturaConverter**: Fast, lightweight, markdown-only (no JSON)
- **ReadabilityConverter**: Mozilla's readability extraction (HTML-focused)

Selected via env var `HTML_CONVERTER_BACKEND` (default: `crawl4ai`).  
For Flow B, converter is called with pre-rendered HTML; no outbound fetch occurs.

---

## Cache Semantics (Unchanged)

### L1 Cache (Scrape Cache)
- **Key**: `sha256(url + normalized-params + action-hash)`
- **TTL**: 6 hours (default)
- **Entries**: Valid across backend swaps (Firecrawl ↔ Crawl4AI) because key is backend-agnostic
- **Resume**: In crawls, L1 hit means page was already fetched; skip network, use cached content

### L2 Cache (Enrichment Cache)
- **Key**: `/{provider}/{model}/{version}/sha256(prompt + content).json`
- **TTL**: 7 days (default)
- **Backend**: S3 (production) or local filesystem (dev)

---

## Deployment Changes

### Docker Compose (Local Dev)
- **Removed**: `firecrawl` service (two containers: main + playwright)
- **Added**: `crawl4ai` service (single container)
- Orchestrator no longer depends on Firecrawl; now depends on Crawl4AI
- All service discovery hostnames unchanged (e.g., `orchestrator:8001`)

### AWS CDK (Production)
- **Removed**: `FirecrawlServiceStack`
- **Added**: `Crawl4AIStack`
- App.ts wires in Crawl4AI at dependency level before Orchestrator
- Orchestrator security group egress rule updated to call Crawl4AI (port 8000 instead of 3002)
- Crawl4AI security group created; only accepts from Orchestrator SG

### Environment Variables
```bash
# Old
FIRECRAWL_URL=http://firecrawl:3002

# New
HTML_CONVERTER_BACKEND=crawl4ai  # or trafilatura, readability
```

---

## Status Codes (Unchanged from v.1)

- **401**: Missing or invalid API key on platform
- **409**: Domain lock conflict (another job holds the lock)
- **430**: Platform-imposed throttle (quota or per-domain rate limit)
- **531**: Target site unavailable or blocking (includes detected 429s)
- **503**: Scrape backend unavailable (previously Firecrawl, now Crawl4AI)

---

## What Stays Completely Unchanged

- Platform API contract (endpoints, request/response shapes)
- Browser Service behavior, session ownership, action execution
- Egress Proxy rate limiting and 429 detection
- Domain locking (DynamoDB TTL)
- L1/L2 cache keys and modes
- LLM enrichment with provider abstraction
- Authentication, quotas, and security model
- One-command deploy and teardown
- Local POC via docker-compose

---

## Testing & Validation

### Before Cutover
1. **Extraction Quality Benchmark**: Run sample of v.1-captured URLs through Crawl4AI; validate Levenshtein ratio ≥ 0.95 on body text
2. **Schema Extraction**: Verify Crawl4AI's structured JSON matches provided schema
3. **Resume Semantics**: Resubmit half-completed crawl; verify resumed pages come from L1, new pages hit network
4. **429 Hard-stop**: Inject HTTP 429 into Egress Proxy response; verify crawl halts and no new pages start
5. **HTML Converter Pluggability**: Switch HTML_CONVERTER_BACKEND and verify behavior for Flow B

### Deployment Validation
- Health checks pass for all services
- Orchestrator can reach Crawl4AI via service discovery
- L1 cache entries from v.1 (Firecrawl-era) are cache hits under v.2 (Crawl4AI)

---

## Open Items / Future Work

1. **Image pinning**: Pin Crawl4AI container image to specific digest (not `latest`)
2. **In-flight crawl migration**: Define plan for draining Firecrawl-managed crawls at cutover
3. **Logging schema**: Define success-path logging (currently only error-logging fully specified)
4. **Counsel review**: Verify Apache-2.0 compliance and closure of AGPL §13 concerns

---

## Files Changed / Added

### New Files
- `orchestrator/crawl4ai_client.py` — Crawl4AI SDK wrapper (containment boundary)
- `orchestrator/converters/base.py` — Pluggable HTML converters
- `orchestrator/converters/__init__.py`
- `orchestrator/services/crawl_orchestrator.py` — CrawlFrontier (frontier management)
- `infra/lib/stacks/crawl4ai-stack.ts` — Crawl4AI ECS service definition (1 vCPU / 2 GB with 1 GB shm)
- `CRAWL4AI_REFINEMENTS.md` — Latest upstream best practices and configuration

### Modified Files
- `orchestrator/main.py` — Lifespan: instantiate Crawl4AIClient and HTMLConverter
- `orchestrator/config.py` — Add html_converter_backend setting
- `orchestrator/routers/scrape.py` — Use Crawl4AI instead of Firecrawl; refactor HTML conversion
- `orchestrator/routers/crawl.py` — Rewritten: frontier-based loop with link discovery
- `orchestrator/services/job_store.py` — Add set_frontier/get_frontier methods
- `orchestrator/requirements.txt` — Add crawl4ai, trafilatura, readability-lxml, html2text
- `docker-compose.yml` — Replace Firecrawl with Crawl4AI; remove playwright-service
- `.env.example` — Add HTML_CONVERTER_BACKEND
- `infra/bin/app.ts` — Import and wire in Crawl4AIStack
- `infra/lib/stacks/orchestrator-stack.ts` — Update props and environment variables
- `.gitignore` — Add `.env.deploy`, `cdk-outputs.json`, `deploy.log`

### Removed / Deprecated
- `orchestrator/firecrawl_client.py` (replaced by `crawl4ai_client.py`)
- Firecrawl service from docker-compose.yml and CDK

---

## Compliance Notes

### Licensing
- **Crawl4AI**: Apache-2.0 (v0.8.0, permissive, no reciprocal obligations)
- **Trafilatura**: GNU LGPL-3.0+ (optional; only if HTML_CONVERTER_BACKEND=trafilatura)
- **Readability-lxml**: Apache-2.0 (optional; only if HTML_CONVERTER_BACKEND=readability)
- **Web Acquisition Platform**: Apache-2.0 / MIT compatible

**Note:** Crawl4AI is distributed as a pre-built Docker image (ghcr.io/unclecode/crawl4ai:0.8.0). No source modifications; upstream library consumed as-is.

### Containment
- Single point of contact: `crawl4ai_client.py`
- No other file imports Crawl4AI SDK types
- All responses translated to platform types (ExtractedDocument) before leaving module
- Facilitates future backend swaps

---

## Crawl4AI API Endpoints (Available for Future Use)

The upstream Crawl4AI service exposes additional endpoints beyond current v.2 usage:

| Endpoint | Method | Purpose | v.2 Status |
|---|---|---|---|
| `/crawl` | POST | Synchronous page crawl | **In use** |
| `/html` | POST | Extract preprocessed HTML | **In use** (via `extract_html`) |
| `/crawl/job` | POST | Asynchronous crawl with optional webhook | Available (not used) |
| `/crawl/stream` | POST | Stream results as pages complete | Available (consider for v.2.1: 100+ page crawls) |
| `/screenshot` | POST | Capture webpage screenshot | Available (not used) |
| `/pdf` | POST | Generate PDF document | Available (not used) |
| `/execute_js` | POST | Run JavaScript on pages | Available (not used) |
| `/monitor/health` | GET | System health snapshot (CPU, memory, browser pool) | Available (used in deployment health checks) |
| `/monitor/requests` | GET | Request statistics and metrics | Available (not used) |
| `/monitor/ws` | WS | Real-time WebSocket monitoring | Available (not used) |

**Future Expansion Opportunities:**
- `/crawl/job` + webhooks → notify Orchestrator when Crawl4AI completes crawl
- `/crawl/stream` → stream page results to client as they arrive (better UX for large crawls)
- `/monitor/health` → integrate into platform observability dashboard

---

## Migration Checklist (from v.1 to v.2)

- [ ] Code review of crawl_orchestrator.py frontier logic
- [ ] Run extraction quality benchmark (Levenshtein ≥ 0.95)
- [ ] Verify resume semantics with test crawl
- [ ] Test 429 hard-stop behavior
- [ ] Verify L1 cache hits with v.1 entries
- [ ] Update health check endpoints for Crawl4AI service
- [ ] Update deployment runbook and monitoring
- [ ] Counsel sign-off on Apache-2.0 compliance
- [ ] Communicate breaking changes (none; v1 clients work unchanged)

---

**Last updated**: 2026-05-15  
**Implementation status**: Ready for testing and QA
