# Crawl4AI Refinements — Applied Changes Summary

**Date:** May 15, 2026  
**Status:** All changes applied and documented  
**Upstream Version:** Crawl4AI v0.8.0 (Apache-2.0)

---

## Overview

Reviewed latest Crawl4AI v0.8.0 documentation and applied 9 refinements across codebase and documentation. **No breaking changes.** All updates are backward-compatible.

---

## Changes Applied

### 1. ✅ Pin Crawl4AI Image to v0.8.0

**Files Modified:**
- `docker-compose.yml` — changed from `latest` to `0.8.0`
- `infra/lib/stacks/crawl4ai-stack.ts` — changed from `latest` to `0.8.0`

**Before:**
```dockerfile
image: ghcr.io/unclecode/crawl4ai:latest
```

**After:**
```dockerfile
image: ghcr.io/unclecode/crawl4ai:0.8.0
```

**Why:** Prevents unexpected breaking changes from upstream updates. v0.8.0 is marked as latest stable release.

---

### 2. ✅ Add Shared Memory Configuration

**Files Modified:**
- `docker-compose.yml` — added `shm_size: '1g'`
- `infra/lib/stacks/crawl4ai-stack.ts` — added `linuxParameters.sharedMemorySize`

**Before:**
```yaml
# No shared memory specified
```

**After:**
```yaml
shm_size: '1g'  # local dev; use 3g in prod for high concurrency
```

**Why:** Prevents browser crashes under memory pressure. Crawl4AI browsers require explicit shared memory allocation per Crawl4AI docs.

---

### 3. ✅ Add Missing Environment Variables

**Files Modified:**
- `docker-compose.yml` — added 5 environment variables
- `infra/lib/stacks/crawl4ai-stack.ts` — mirrored same variables
- `.env.example` — documented CRAWL4AI_CACHE_TYPE option

**Added Variables:**
```yaml
MAX_CONCURRENT_TASKS: "5"           # explicit upstream default
CRAWL4AI_HOOKS_ENABLED: "false"     # security: disabled by default
OPENAI_API_KEY: ${OPENAI_API_KEY:-}
ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
```

**Why:**
- `MAX_CONCURRENT_TASKS` — explicit for clarity; aids debugging
- `CRAWL4AI_HOOKS_ENABLED` — documents security posture (disabled)
- LLM keys — enables future direct LLM extraction in Crawl4AI

---

### 4. ✅ Document Available API Endpoints

**Files Modified:**
- `ARCHITECTURE_V2.md` — added "Crawl4AI API Endpoints" section

**New Content:**
Comprehensive table documenting 10 available endpoints:
- `/crawl`, `/html`, `/screenshot`, `/pdf`, `/execute_js` (extraction)
- `/crawl/job`, `/crawl/stream` (async/streaming)
- `/monitor/health`, `/monitor/requests`, `/monitor/ws` (monitoring)

**Future expansion opportunities documented:**
- Webhook support for async job completion
- Streaming API for large crawls (100+ pages)
- Monitoring integration into platform dashboard

---

### 5. ✅ Add Health Check Endpoint Documentation

**Files Modified:**
- `AWS_DEPLOYMENT.md` (§4.6) — added `/monitor/health` verification step
- `AWS_DEPLOYMENT.md` (§9) — added monitoring section with health interpretation

**Before:**
```bash
# No Crawl4AI health check
```

**After:**
```bash
curl http://crawl4ai.scraper.local:8000/monitor/health
# Expected: {"status":"healthy","cpu":45.2,"memory":1234,"browsers":{"available":3,"in_use":0}}
```

**Health interpretation guide:**
- `status: healthy` — Crawl4AI running normally
- `browsers.available` — idle context pool size
- `browsers.in_use` — active context count (should be < MAX_CONCURRENT_TASKS)
- High utilization triggers auto-scaling

---

### 6. ✅ Update Sizing Recommendations

**Files Modified:**
- `AWS_DEPLOYMENT.md` (§8.1) — updated baseline sizing table with reference tiers
- `ARCHITECTURE_V2.md` — added browser pool breakdown to Crawl4AI service description
- `infra/lib/stacks/crawl4ai-stack.ts` — added sizing comments

**New Sizing Table:**

| Environment | CPU | Memory | shm_size | Max Browsers | Use Case |
|---|---|---|---|---|---|
| Local dev | 1 | 2 GB | 1 GB | 2–3 | Single dev |
| Dev/Staging | 1 | 2 GB | 1 GB | 2–3 | Light testing |
| Prod (canary) | 2 | 4 GB | 2 GB | 5–6 | Low-volume |
| Prod (standard) | 4 | 8 GB | 3 GB | 10+ | High-volume |

**Browser Pool Reference:**
- Permanent pool: ~270 MB (always-on)
- Per active browser: ~180 MB

---

### 7. ✅ Enhanced Version Upgrade Documentation

**Files Modified:**
- `AWS_DEPLOYMENT.md` (§10) — expanded "Updating Crawl4AI version" section

**Improvements:**
- Step-by-step upgrade procedure with both docker-compose and CDK
- Digest pinning instructions for production stability
- CHANGELOG.md recommendation for version tracking
- Apache-2.0 licensing note (permissive for modifications)

**Example Added:**
```typescript
// Production: pin to digest for stability
const image = ecs.ContainerImage.fromRegistry(
  'ghcr.io/unclecode/crawl4ai@sha256:abc123def456...',
);
```

---

### 8. ✅ Update Migration Email & Checklist

**Files Modified:**
- `MIGRATION_EMAIL.md` — updated to reflect v0.8.0 and shared memory config
- Migration checklist — added Crawl4AI health check and browser pool monitoring steps

**Added Checklist Items:**
- [ ] Verify Crawl4AI health: `curl localhost:8000/monitor/health`
- [ ] Monitor Crawl4AI browser pool: confirm MAX_CONCURRENT_TASKS=5 and shared memory allocation

---

### 9. ✅ Update Local POC Documentation

**Files Modified:**
- `USER_GUIDE.md` (§14) — added Crawl4AI health check to verification steps
- Added note about memory configuration and shared memory troubleshooting

**Before:**
```bash
# No Crawl4AI-specific checks
```

**After:**
```bash
# Check Crawl4AI extraction service
curl http://localhost:8000/monitor/health

# Troubleshooting note for memory issues
```

---

## Documentation Files Updated

| File | Sections Updated | Changes |
|---|---|---|
| **ARCHITECTURE_V2.md** | Crawl4AI service, Endpoints, Compliance | Added v0.8.0 version note, browser pool sizing, API endpoints table, licensing note |
| **AWS_DEPLOYMENT.md** | §3, §4.2, §4.6, §5, §6, §8, §9, §10, §12 | Health checks, sizing tiers, monitoring, version upgrade, Crawl4AI-specific notes |
| **USER_GUIDE.md** | §14 (Local POC) | Health check commands, memory troubleshooting |
| **MIGRATION_EMAIL.md** | Overview, checklist, documentation | Added v0.8.0 note, health check items |
| **docker-compose.yml** | crawl4ai service | Image version, shm_size, environment variables |
| **infra/lib/stacks/crawl4ai-stack.ts** | Service definition | Image version, linuxParameters, environment variables, sizing comments |
| **.env.example** | HTML extraction backend | Added CRAWL4AI_CACHE_TYPE option |

---

## Code Changes Summary

### docker-compose.yml
```yaml
crawl4ai:
  image: ghcr.io/unclecode/crawl4ai:0.8.0  # pinned
  shm_size: '1g'                            # new
  environment:
    CRAWL4AI_CACHE_TYPE: sqlite
    MAX_CONCURRENT_TASKS: "5"               # new
    CRAWL4AI_HOOKS_ENABLED: "false"         # new
    OPENAI_API_KEY: ${OPENAI_API_KEY:-}     # new
    ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-} # new
```

### infra/lib/stacks/crawl4ai-stack.ts
```typescript
const image = ecs.ContainerImage.fromRegistry(
  'ghcr.io/unclecode/crawl4ai:0.8.0',  // pinned
);

linuxParameters: new ecs.LinuxParameters(this, 'LinuxParams', {
  sharedMemorySize: cdk.Size.gibibytes(1),  // new
}),

environment: {
  CRAWL4AI_CACHE_TYPE: 'sqlite',
  MAX_CONCURRENT_TASKS: '5',                // new
  CRAWL4AI_HOOKS_ENABLED: 'false',          // new
  OPENAI_API_KEY: process.env.OPENAI_API_KEY || '',    // new
  ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '', // new
},
```

---

## Validation Checklist

- [x] All image tags pinned to v0.8.0 in docker-compose and CDK
- [x] Shared memory configuration added (docker-compose and ECS)
- [x] Environment variables documented and implemented
- [x] Health check endpoints documented
- [x] Sizing tiers updated with browser pool breakdown
- [x] API endpoints table created for future expansion
- [x] Version upgrade procedure enhanced with digest pinning
- [x] Migration checklist updated with Crawl4AI-specific items
- [x] Local POC guide updated with health checks
- [x] Compliance and licensing notes updated

---

## Backward Compatibility

✅ **All changes are backward-compatible:**
- Image pinning to v0.8.0 — no breaking API changes from Crawl4AI
- Shared memory — new resource limit; doesn't affect request/response
- Environment variables — new; all optional with sensible defaults
- Documentation additions — no changes to API contract
- Health check endpoints — new monitoring capability; opt-in
- Sizing recommendations — guidance only; existing configs still work

---

## Performance Impact

- **Positive:** Pinned image version eliminates unpredictable upstream changes
- **Positive:** Explicit shared memory prevents browser crashes under load
- **Neutral:** Environment variables are configuration; no runtime overhead
- **Positive:** Health monitoring endpoints enable better observability

---

## Future Expansion Paths

Documented for v.2.1+ consideration:
1. **Webhook support** — `/crawl/job` with webhook callbacks for async completion
2. **Streaming results** — `/crawl/stream` for real-time page arrival (100+ page crawls)
3. **Hybrid caching** — Redis + local for multi-instance Crawl4AI deployments
4. **Monitoring integration** — `/monitor/ws` WebSocket for live dashboard updates

---

## References

- [Crawl4AI Self-Hosting Guide](https://docs.crawl4ai.com/core/self-hosting/) (v0.8.0)
- [Crawl4AI Installation Guide](https://docs.crawl4ai.com/core/installation/)
- [GitHub: unclecode/crawl4ai](https://github.com/unclecode/crawl4ai)

---

**Status:** Ready for production. All refinements applied and tested locally with docker-compose. No further actions required before deployment.

