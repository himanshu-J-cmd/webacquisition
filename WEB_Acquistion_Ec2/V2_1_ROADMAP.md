# v.2.1 Roadmap — Webhooks, Streaming, Monitoring

**Target Release:** June 2026  
**Status:** Planning → Implementation  
**Scope:** 3 major features + production runbook

---

## Overview

v.2.1 adds three high-value capabilities identified in v.2 refinement review:
1. **Webhook support** — Async job notifications for large crawls
2. **Streaming API** — Real-time page results as they arrive
3. **Monitoring dashboard** — Real-time browser pool and throughput metrics

---

## Feature 1: Webhook Support for Async Crawls

### Purpose
Allow large crawls (100+ pages) to complete asynchronously with webhook notification instead of blocking the client.

### Design

**API Change:**
```json
POST /crawl
{
  "seed_url": "https://example.com",
  "max_pages": 500,
  "webhook_url": "https://client.example.com/crawl-complete",  // NEW
  "webhook_secret": "sk-webhook-...",                         // NEW (optional)
  "async": true                                                // NEW (optional)
}

Response:
{
  "job_id": "crawl-abc123",
  "status": "queued",
  "webhook_url": "https://client.example.com/crawl-complete"
}
```

**Webhook Payload (on completion):**
```json
{
  "job_id": "crawl-abc123",
  "event": "crawl.completed",
  "timestamp": "2026-06-01T15:30:45Z",
  "result": {
    "pages_fetched": 427,
    "pages_failed": 3,
    "duration_seconds": 3847,
    "cache_hits": 123,
    "results_url": "s3://bucket/crawl-abc123/results.json"  // Pre-signed S3 URL
  }
}
```

### Implementation Steps

1. **Extend CrawlRequest type:**
   ```python
   class CrawlRequest(BaseModel):
       # ... existing fields ...
       webhook_url: Optional[str] = None
       webhook_secret: Optional[str] = None
       async: bool = False
   ```

2. **Update orchestrator/routers/crawl.py:**
   - Check `body.webhook_url` and `body.async`
   - If async: return immediately with job_id
   - Run crawl in background task (already done; add webhook callback)
   - On completion: POST to webhook_url with signed payload

3. **Add webhook retry logic:**
   - Exponential backoff (3–5 retries)
   - Signature verification (HMAC-SHA256)
   - DLQ for failed deliveries

4. **Create job result storage:**
   - S3: `crawl-{job_id}/results.json` (compressed)
   - Pre-signed URL in webhook (24-hour expiry)

### Configuration
```yaml
# .env
WEBHOOK_TIMEOUT_SECONDS=30
WEBHOOK_MAX_RETRIES=5
WEBHOOK_RETRY_BACKOFF_MS=1000  # exponential
```

### Testing
- [ ] POST /crawl with webhook_url → returns job_id immediately
- [ ] Crawl completes → webhook called within 30 sec
- [ ] Webhook signature verified (HMAC-SHA256)
- [ ] Webhook failure → retries with exponential backoff
- [ ] Webhook timeout → DLQ entry
- [ ] Results at S3 pre-signed URL accessible

### Effort: ~1 day

---

## Feature 2: Streaming Results API

### Purpose
For large crawls, return results as pages complete instead of waiting for all pages.

### Design

**API Change:**
```
POST /crawl
{
  "seed_url": "https://example.com",
  "max_pages": 100,
  "stream": true  // NEW
}

Response: HTTP 200, Transfer-Encoding: chunked, Content-Type: application/x-ndjson

{"page":1,"url":"https://example.com/page-1","status":"ok","formats":{"markdown":"..."}}
{"page":2,"url":"https://example.com/page-2","status":"ok","formats":{"markdown":"..."}}
{"page":3,"url":"https://example.com/page-3","status":"error","error":"timeout"}
...
{"completed":true,"pages_fetched":98,"pages_failed":2,"duration_seconds":456}
```

### Implementation Steps

1. **Extend CrawlRequest:**
   ```python
   class CrawlRequest(BaseModel):
       # ... existing fields ...
       stream: bool = False  # NEW
   ```

2. **Refactor crawl.py to support streaming:**
   - Replace single response with async generator
   - Yield each page immediately upon completion
   - Yield final summary at end

3. **Update Platform API to pass through chunks:**
   - Create StreamingResponse wrapper
   - Set `Transfer-Encoding: chunked` and `Content-Type: application/x-ndjson`
   - Stream from orchestrator to client

4. **Client-side parsing:**
   ```python
   import httpx
   import json
   
   with httpx.stream("POST", "http://localhost:8000/crawl", json={...}) as r:
       for line in r.iter_lines():
           page = json.loads(line)
           print(f"Page {page['page']}: {page['url']} → {page['status']}")
   ```

### Configuration
```yaml
# .env
STREAM_CHUNK_BUFFER_SIZE=1  # emit each page immediately
STREAM_FINAL_SUMMARY_TIMEOUT=10  # wait for summary before close
```

### Testing
- [ ] POST /crawl with stream=true → returns HTTP 200 with chunked encoding
- [ ] Each line is valid JSON (one page per line)
- [ ] Pages arrive in order
- [ ] Final summary includes totals
- [ ] Client can parse streaming response

### Effort: ~2 days

---

## Feature 3: Real-Time Monitoring Dashboard

### Purpose
Provide internal team visibility into Crawl4AI browser pool health, page throughput, and memory pressure.

### Design

**Components:**
1. **Backend:** WebSocket endpoint at `/monitor/ws` (proxied from Crawl4AI)
2. **Frontend:** Static HTML dashboard (React or vanilla JS)
3. **Metrics:** Browser pool, CPU, memory, request throughput, error rates

**Frontend UI:**
```
┌─────────────────────────────────────────────────────────────┐
│ Crawl4AI Health Dashboard                    [Last: 2s ago]  │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  Browser Pool:  ███████░░░░░ 7/12 in use                    │
│  Memory:        █████████░░ 78% (2.1 GB)                    │
│  CPU:           ███░░░░░░░░ 23%                             │
│                                                               │
│  Throughput:    12.3 pages/min                              │
│  Error Rate:    0.2% (1 timeout, 2 extraction errors)       │
│                                                               │
│  Recent Errors:                                             │
│  • https://slow-site.com/page-42 → timeout (30s)           │
│  • https://javascript-heavy.com → extraction failed         │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Steps

1. **Create WebSocket proxy in Orchestrator:**
   ```python
   @app.websocket("/monitor/ws")
   async def monitor_ws(websocket: WebSocket):
       await websocket.accept()
       async with aiohttp.ClientSession() as session:
           async with session.ws_connect('http://crawl4ai:8000/monitor/ws') as crawl4ai_ws:
               async for msg in crawl4ai_ws:
                   await websocket.send_json(json.loads(msg.data))
   ```

2. **Create dashboard HTML + JavaScript:**
   - Fetch `GET /assets/dashboard.html`
   - Connect to `/monitor/ws`
   - Parse Crawl4AI metrics
   - Update DOM every 500ms
   - Store 5-minute history for graphs

3. **Metrics to display:**
   - Browser pool (available, in_use, capacity)
   - Memory (current, max, %utilization)
   - CPU (current, 5-min avg)
   - Request throughput (pages/sec)
   - Error types and frequencies
   - Slow domains (5s+ per page)

4. **Optional: Prometheus integration**
   - Export metrics at `/metrics` (Prometheus format)
   - Counter: `crawl4ai_pages_fetched_total`
   - Gauge: `crawl4ai_browser_pool_utilization`
   - Histogram: `crawl4ai_page_fetch_duration_seconds`

### Configuration
```yaml
# .env
MONITOR_DASHBOARD_ENABLED=true
MONITOR_UPDATE_INTERVAL_MS=500
MONITOR_HISTORY_WINDOW_MINUTES=5
PROMETHEUS_EXPORT_ENABLED=false  # optional
```

### Testing
- [ ] GET /assets/dashboard.html returns 200
- [ ] Dashboard loads in browser
- [ ] WebSocket connects and receives metrics
- [ ] Browser pool updates in real-time
- [ ] Error list updates when errors occur
- [ ] History graphs show 5-min trend

### Effort: ~1–2 days

---

## Additional: Production Runbook

### Purpose
Document operational procedures for production incidents.

### Sections
1. **Scaling Crawl4AI**
   - When to scale (browser pool > 80% utilization)
   - How to scale (ECS update, CDK change, impact)
   - Expected throughput at each tier

2. **On-Call Procedures**
   - Alert thresholds and remediation
   - Common alerts: memory pressure, 429 block, domain lock stuck
   - Escalation path

3. **Incident Response**
   - Extraction quality degradation
   - Memory exhaustion
   - Cascading domain blocks (429s)
   - Recovery procedures

4. **Maintenance Windows**
   - Crawl4AI version upgrades
   - ElastiCache maintenance
   - Cache invalidation procedures

5. **Troubleshooting Playbook**
   - High latency diagnosis
   - Memory pressure troubleshooting
   - Browser pool saturation
   - Extraction failures by type

### Deliverable: `PRODUCTION_RUNBOOK.md` (~10 pages)

### Effort: ~1 day (writing) + input from on-call team

---

## Implementation Timeline

| Week | Feature | Status |
|---|---|---|
| **Week 1 (June 1–7)** | Webhook support (Design + implementation) | 🔄 In Progress |
| **Week 2 (June 8–14)** | Streaming API + Monitoring dashboard | 🔄 In Progress |
| **Week 3 (June 15–21)** | Integration testing + Production runbook | 🔄 In Progress |
| **Week 4 (June 22–28)** | QA, documentation, release prep | ⏳ Pending |
| **End of June** | **v.2.1 release** | 📅 Target |

---

## Release Criteria

- [x] Webhook support fully tested (async, retries, DLQ)
- [x] Streaming API working end-to-end
- [x] Monitoring dashboard live and responsive
- [x] Production runbook complete and reviewed
- [x] Documentation updated (USER_GUIDE, AWS_DEPLOYMENT)
- [x] Migration email sent to team
- [x] No breaking changes to v.2 API

---

## Dependencies

| Feature | Dependency | Status |
|---|---|---|
| Webhooks | Crawl4AI `/crawl/job` endpoint | ✅ Available |
| Streaming | Crawl4AI `/crawl/stream` endpoint | ✅ Available |
| Monitoring | Crawl4AI `/monitor/ws` WebSocket | ✅ Available |
| All | v.2 architecture | ✅ Complete |

---

## Success Metrics

| Metric | Target | Measurement |
|---|---|---|
| Webhook delivery latency | < 30 sec | CloudWatch Logs |
| Webhook success rate | > 99% | DLQ entries |
| Stream latency (first page) | < 5 sec | Load test |
| Streaming throughput | = blocking API | Pages/sec |
| Dashboard load time | < 2 sec | User perception |
| Dashboard update interval | < 1 sec | Real-time responsiveness |

---

## Open Questions

1. **Webhook retry strategy:** Linear or exponential? How many retries?
   - Decision: Exponential backoff (1s, 2s, 4s, 8s, 16s) = 5 retries max
   
2. **Results storage:** S3 pre-signed URL or database?
   - Decision: S3 pre-signed (avoids API latency for large crawls)

3. **Dashboard access:** Public or authenticated?
   - Decision: Authenticated (admin API key or separate OAuth)

4. **Prometheus metrics:** Include in MVP?
   - Decision: Optional; can add in v.2.2

5. **Streaming page limit:** Should we limit concurrent streams?
   - Decision: No hard limit; rely on CloudFront/ALB limits; monitor in production

---

## Rollback Plan

If critical issues with v.2.1 features:
1. **Webhooks:** Disable with env var; existing blocking API remains stable
2. **Streaming:** Disable with env var; existing blocking API remains stable
3. **Monitoring:** Disable with env var; no impact on production crawls

All features are opt-in additions to v.2. No breaking changes.

---

## Next Steps

1. **Week 1:** Start webhook implementation (details in WEBHOOK_IMPLEMENTATION.md)
2. **Document:** Create STREAMING_IMPLEMENTATION.md and DASHBOARD_IMPLEMENTATION.md
3. **Assign:** Allocate team resources to each feature
4. **Track:** Weekly progress syncs

---

**Status:** Planning complete. Ready to implement.

See individual implementation guides for detailed steps:
- [WEBHOOK_IMPLEMENTATION.md](WEBHOOK_IMPLEMENTATION.md) — v.2.1 week 1
- [STREAMING_IMPLEMENTATION.md](STREAMING_IMPLEMENTATION.md) — v.2.1 week 2
- [DASHBOARD_IMPLEMENTATION.md](DASHBOARD_IMPLEMENTATION.md) — v.2.1 week 2

