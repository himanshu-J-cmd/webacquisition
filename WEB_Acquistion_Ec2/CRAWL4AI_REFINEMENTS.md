# Crawl4AI v0.8.0 — Documentation Refinements & Recommendations

**Date:** May 15, 2026  
**Status:** Review complete; refinements recommended  
**Reference:** [Self-Hosting Guide](https://docs.crawl4ai.com/core/self-hosting/), [Installation Guide](https://docs.crawl4ai.com/core/installation/)

---

## Summary

After reviewing the official Crawl4AI v0.8.0 documentation, the v.2 architecture is well-aligned with upstream best practices. **No breaking changes detected.** However, several refinements are recommended for production reliability, security, and performance.

---

## Key Findings

### 1. **Image Version — Pin to v0.8.0 (Not `latest`)**

**Current State (v.2):**
```dockerfile
# docker-compose.yml
image: ghcr.io/unclecode/crawl4ai:latest
```

**Recommendation:**
Pin to a specific version digest to prevent unexpected behavior from upstream updates.

```dockerfile
# Upstream recommends v0.8.0 as stable
image: ghcr.io/unclecode/crawl4ai:0.8.0@sha256:<digest>
```

**Why:** v0.8.0 is marked as the latest stable release. Using `latest` carries risk of breaking changes in minor releases.

**Update Required:**
- [ ] `docker-compose.yml` — update image tag
- [ ] `infra/lib/stacks/crawl4ai-stack.ts` — update image tag
- [ ] Document the pinned digest in `ARCHITECTURE_V2.md`

---

### 2. **Shared Memory (shm) Configuration — Add to Docker Compose & ECS**

**Current State (v.2):**
```yaml
# docker-compose.yml — missing shm-size
crawl4ai:
  image: ghcr.io/unclecode/crawl4ai:latest
  # No shm-size specified
```

**Recommendation:**
Add `--shm-size=3g` (prod) or `--shm-size=1g` (dev) to prevent browser crashes.

```yaml
# docker-compose.yml
crawl4ai:
  image: ghcr.io/unclecode/crawl4ai:0.8.0
  shm_size: '1g'  # for local dev; use 3g in prod
  environment:
    MAX_CONCURRENT_TASKS: "5"
```

**Why:** Crawl4AI's browser pool can exhaust shared memory without explicit allocation. The docs note: "Allocate at least 4GB RAM; more recommended for heavy use."

**ECS Update Required:**
- [ ] `infra/lib/stacks/crawl4ai-stack.ts` — set `linuxParameters.sharedMemorySize` in container definition

---

### 3. **Browser Pool Management — Configure Resource Limits**

**Current State (v.2):**
```typescript
// infra/lib/stacks/crawl4ai-stack.ts
cpu: 1024,        // 1 vCPU
memory: 2048,     // 2 GB
```

**Recommendation:**
Docs indicate browser pool has three tiers:
- **Permanent pool:** ~270 MB (always-on)
- **Hot pool:** ~180 MB each (frequently reused)
- **Cold pool:** ~180 MB each (idle)

For 2 GB allocation, assume 1–2 concurrent browser contexts. For production crawls, recommend 4 GB (2 vCPU / 4 GB).

**Updated Sizing Table (for ARCHITECTURE_V2.md & AWS_DEPLOYMENT.md):**

| Environment | CPU | Memory | Max Browsers | Use Case |
|---|---|---|---|---|
| Local dev | 1 | 2 GB | 2–3 | Single dev, testing |
| Dev/Staging | 1 | 2 GB | 2–3 | Light crawl testing |
| Prod (canary) | 2 | 4 GB | 5–6 | Low-volume crawls |
| Prod (standard) | 4 | 8 GB | 10+ | High-volume crawls |

**Update Required:**
- [ ] `ARCHITECTURE_V2.md` — add browser pool sizing section
- [ ] `infra/lib/stacks/crawl4ai-stack.ts` — update comments to reflect scaling tiers

---

### 4. **Environment Variables — Add Missing Configuration Options**

**Current State (v.2):**
```yaml
# docker-compose.yml
environment:
  CRAWL4AI_CACHE_TYPE: sqlite
```

**Recommended Additions:**

```yaml
environment:
  CRAWL4AI_CACHE_TYPE: sqlite        # or 'hybrid' (Redis + local) for prod
  MAX_CONCURRENT_TASKS: "5"          # upstream default; explicit for clarity
  CRAWL4AI_HOOKS_ENABLED: "false"    # disabled by default (security)
  # Optional: for production with LLM extraction
  OPENAI_API_KEY: ${OPENAI_API_KEY:-}
  ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
```

**Why:**
- `MAX_CONCURRENT_TASKS` — upstream defaults to 5; making it explicit aids debugging
- `CRAWL4AI_HOOKS_ENABLED` — hooks are security-sensitive; document the disabled state
- LLM keys — Crawl4AI can run LLM extraction directly (e.g., structured extraction); document the capability

**Update Required:**
- [ ] `docker-compose.yml` — add `MAX_CONCURRENT_TASKS` and `CRAWL4AI_HOOKS_ENABLED`
- [ ] `infra/lib/stacks/crawl4ai-stack.ts` — mirror these env vars in ECS task definition
- [ ] `.env.example` — add `CRAWL4AI_CACHE_TYPE` option

---

### 5. **Health Check Endpoint — Implement `/monitor/health`**

**Current State (v.2):**
`AWS_DEPLOYMENT.md` (§4.6 "Verify Health") doesn't include Crawl4AI health check.

**Upstream Capability:**
```
GET /monitor/health
```

Returns system health snapshot (CPU, memory, browser pool status).

**Recommendation:**
Add Crawl4AI health check to deployment verification.

```bash
# AWS_DEPLOYMENT.md §4.6 — add this step
curl http://crawl4ai.scraper.local:8000/monitor/health
# Expected response:
# {
#   "status": "healthy",
#   "cpu": 45.2,
#   "memory": 1234,
#   "browsers": { "available": 3, "in_use": 1 }
# }
```

**Update Required:**
- [ ] `AWS_DEPLOYMENT.md` (§4.6) — add `/monitor/health` check
- [ ] `ARCHITECTURE_V2.md` — document monitoring endpoints available

---

### 6. **API Endpoints — Document Available Crawl4AI Endpoints**

**Current State (v.2):**
`crawl4ai_client.py` only exposes:
- `scrape(request)`
- `extract_html(html, formats, schema)`
- `discover_links(html, url)`

**Upstream Endpoints (Available but Unused):**
```
POST /crawl/job         — async crawl with webhook
POST /screenshot        — capture webpage
POST /pdf              — generate PDF
POST /execute_js       — run JavaScript
GET /monitor/requests  — request statistics
WS /monitor/ws         — real-time WebSocket monitoring
```

**Recommendation:**
Document which endpoints are used vs. available for future expansion.

**Update Required:**
- [ ] `ARCHITECTURE_V2.md` — add "Crawl4AI API Endpoints" section with available endpoints
- [ ] `crawl4ai_client.py` — add comment listing unused endpoints and when to extend

---

### 7. **Streaming & Async — Consider `/crawl/stream` for Long-Running Crawls**

**Current State (v.2):**
`orchestrator/routers/crawl.py` uses blocking calls to `crawl4ai_client.scrape()` in a loop.

**Upstream Capability:**
```
POST /crawl/stream      — streaming results as pages complete
POST /crawl/job         — async with webhook notifications
```

**Recommendation (Low Priority):**
For very large crawls (100+ pages), streaming results could improve user experience. Defer to v.2.1 unless crawl responsiveness is an issue.

**Note:**
Current implementation (blocking loop) is simpler and sufficient for MVP. Upgrade path exists without breaking changes.

---

### 8. **Cache Strategy — Consider Redis Hybrid Mode for Prod**

**Current State (v.2):**
```yaml
environment:
  CRAWL4AI_CACHE_TYPE: sqlite        # local SQLite only
```

**Upstream Recommendation (Implicit):**
Docker docs mention hybrid caching (Redis + local). For distributed Crawl4AI instances (not current v.2 scope), Redis would improve cache hits.

**Current Decision: Keep SQLite**
- v.2 runs single Crawl4AI instance
- L1 cache (our layer) covers most repetition
- SQLite is simpler and sufficient

**Future Consideration (v.2.1):**
If running multiple Crawl4AI instances, switch to `CRAWL4AI_CACHE_TYPE: hybrid` and wire in Redis.

---

### 9. **Webhook Support — Available but Not Implemented**

**Upstream Capability:**
```
POST /crawl/job + webhook_url → async job completion notifications
```

**Current Recommendation:**
Not needed for v.2 (orchestrator polls job state). Document for reference.

**Update Required:**
- [ ] `ARCHITECTURE_V2.md` — mention webhooks as available for future expansion

---

## Refined Configuration (All Changes)

### docker-compose.yml
```yaml
crawl4ai:
  image: ghcr.io/unclecode/crawl4ai:0.8.0  # pinned version
  restart: unless-stopped
  shm_size: '1g'                            # shared memory
  environment:
    CRAWL4AI_CACHE_TYPE: sqlite
    MAX_CONCURRENT_TASKS: "5"
    CRAWL4AI_HOOKS_ENABLED: "false"
    OPENAI_API_KEY: ${OPENAI_API_KEY:-}
    ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
  networks:
    - internal
  depends_on:
    - redis
```

### infra/lib/stacks/crawl4ai-stack.ts
```typescript
// Add to container definition:
linuxParameters: new ecs.LinuxParameters(this, 'LinuxParams', {
  sharedMemorySize: cdk.Size.gibibytes(3),  // prod: 3GB, dev: 1GB
}),
environment: {
  'CRAWL4AI_CACHE_TYPE': 'sqlite',
  'MAX_CONCURRENT_TASKS': '5',
  'CRAWL4AI_HOOKS_ENABLED': 'false',
  'OPENAI_API_KEY': props.openaiApiKey || '',
  'ANTHROPIC_API_KEY': props.anthropicApiKey || '',
},

// Update sizing comment:
// Browser pool: ~270MB permanent + ~180MB per active browser
// Recommend: 2 vCPU / 4 GB for prod (5-6 concurrent)
cpu: cdk.Size.gibibytes(2).toNumber() / 1024,
memory: cdk.Size.gibibytes(4).toNumber(),
```

### AWS_DEPLOYMENT.md (§4.6)
```markdown
### 4.6 Verify Health

#### Platform API
curl $ALB_URL/health

#### Crawl4AI Service
curl http://crawl4ai.scraper.local:8000/monitor/health
# Expected: { "status": "healthy", "browsers": {...} }
```

---

## Implementation Checklist

**Priority: HIGH (Before next release)**
- [ ] Pin Crawl4AI image to `0.8.0` with digest in docker-compose.yml and CDK
- [ ] Add `shm_size: '1g'` to docker-compose.yml
- [ ] Add `linuxParameters.sharedMemorySize` to `crawl4ai-stack.ts`
- [ ] Add environment variables: `MAX_CONCURRENT_TASKS`, `CRAWL4AI_HOOKS_ENABLED`
- [ ] Update sizing table in ARCHITECTURE_V2.md with browser pool breakdown

**Priority: MEDIUM (Nice to have)**
- [ ] Add `/monitor/health` check to AWS_DEPLOYMENT.md (§4.6)
- [ ] Document available Crawl4AI endpoints in ARCHITECTURE_V2.md
- [ ] Add note about webhook/streaming support for future expansion

**Priority: LOW (v.2.1+)**
- [ ] Consider hybrid Redis caching if multi-instance Crawl4AI
- [ ] Evaluate streaming API for large crawls (100+ pages)

---

## Conclusion

**Overall Assessment:** v.2 implementation is well-aligned with Crawl4AI v0.8.0 best practices.

**Key Improvements Needed:**
1. **Pin image version** (v0.8.0) — prevents unexpected upstream changes
2. **Add shm_size** — prevents browser memory exhaustion
3. **Document endpoints** — sets up for future optimization

**No breaking changes required.** All refinements are backward-compatible additive changes.

**Estimated implementation time:** 1–2 hours (mostly configuration updates and doc additions).

---

## References

- [Crawl4AI Self-Hosting Guide (v0.8.0)](https://docs.crawl4ai.com/core/self-hosting/)
- [Crawl4AI Installation Guide](https://docs.crawl4ai.com/core/installation/)
- [GitHub: unclecode/crawl4ai](https://github.com/unclecode/crawl4ai)

