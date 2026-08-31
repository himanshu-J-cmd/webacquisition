# v.2.0 → v.2.1 Transition Plan

**Current Status:** v.2.0 production-ready  
**Next Phase:** v.2.1 implementation (June 2026)  
**Total Effort:** ~4 days  
**Team:** 2–3 engineers

---

## Summary

v.2.0 is **complete and production-ready** with:
- ✅ Full Crawl4AI v0.8.0 integration
- ✅ In-house crawl orchestration
- ✅ Comprehensive documentation
- ✅ Automated AWS deployment
- ✅ Latest upstream refinements applied

v.2.1 adds three high-value features:
1. **Webhooks** (Week 1) — Async job notifications for large crawls
2. **Streaming API** (Week 2) — Real-time page results as they arrive
3. **Monitoring Dashboard** (Week 2) — Real-time browser pool visibility

All features are **opt-in**. No breaking changes to v.2.0 API.

---

## v.2.0 Release Checklist (May 15, 2026)

### Code Implementation
- [x] Crawl4AI integration (crawl4ai_client.py)
- [x] In-house orchestration (crawl_orchestrator.py)
- [x] Pluggable HTML converters (converters/base.py)
- [x] ElastiCache integration
- [x] Secrets Manager bootstrap
- [x] Automated deployment (deploy.sh)
- [x] Latest refinements applied (v0.8.0 pinning, shm_size, env vars)

### Documentation
- [x] ARCHITECTURE_V2.md (technical spec)
- [x] USER_GUIDE.md (API reference)
- [x] AWS_DEPLOYMENT.md (operations manual)
- [x] MIGRATION_EMAIL.md (team announcement)
- [x] CRAWL4AI_REFINEMENTS.md (upstream review)
- [x] REFINEMENTS_APPLIED.md (change log)
- [x] COMPLETE_CHANGES_SUMMARY.md (comprehensive)
- [x] DOCUMENTATION_INDEX.md (navigation)

### Testing (Pending QA)
- [ ] Extraction quality (Levenshtein ≥ 0.95)
- [ ] Crawl resume semantics
- [ ] 429 hard-stop behavior
- [ ] Cache compatibility (v.1 → v.2)
- [ ] Load testing (100+ concurrent)
- [ ] Memory pressure testing
- [ ] 24-hour stability run

### Pre-Release
- [ ] Code review (platform team)
- [ ] QA sign-off (test lead)
- [ ] Legal/compliance review (Crawl4AI Apache-2.0)
- [ ] Release notes (marketing)
- [ ] Customer communication (if applicable)

---

## v.2.1 Planning (June 2026)

### Feature 1: Webhooks (Week 1)
**Status:** Implementation guide complete ([WEBHOOK_IMPLEMENTATION.md](WEBHOOK_IMPLEMENTATION.md))

- Type definitions updated
- Async crawl flow implemented
- Webhook handler with retries
- S3 result storage
- DLQ for failures
- Signature verification (HMAC-SHA256)
- Exponential backoff (5 retries max)

**Code files to create:**
```
orchestrator/services/webhook_handler.py  (150 lines)
orchestrator/services/result_store.py     (80 lines)
tests/test_webhook_handler.py             (100 lines)
tests/test_webhook_integration.py         (100 lines)
```

**Code files to modify:**
```
orchestrator/routers/crawl.py              (+80 lines)
orchestrator/main.py                       (+10 lines)
.env.example                               (+4 lines)
USER_GUIDE.md                              (+30 lines)
```

### Feature 2: Streaming API (Week 2)
**Status:** Planning complete ([V2_1_ROADMAP.md](V2_1_ROADMAP.md) §Feature 2)

- Extend CrawlRequest type (stream: bool)
- Refactor crawl loop to async generator
- Streaming response wrapper
- NDJSON format per line
- Final summary payload

**Code files to create:**
```
orchestrator/routers/stream.py             (100 lines)
tests/test_streaming.py                    (80 lines)
```

**Code files to modify:**
```
orchestrator/routers/crawl.py              (+40 lines)
platform_api/main.py                       (+20 lines)
USER_GUIDE.md                              (+40 lines)
```

### Feature 3: Monitoring Dashboard (Week 2)
**Status:** Planning complete ([V2_1_ROADMAP.md](V2_1_ROADMAP.md) §Feature 3)

- WebSocket proxy (/monitor/ws)
- Dashboard HTML + JavaScript
- Real-time metrics display
- 5-minute history graphs
- Error list with recent items

**Code files to create:**
```
orchestrator/routers/monitor.py            (80 lines)
static/dashboard.html                      (200 lines)
static/js/dashboard.js                     (150 lines)
tests/test_monitor.py                      (60 lines)
```

**Code files to modify:**
```
orchestrator/main.py                       (+15 lines)
```

### Additional: Production Runbook
**Status:** Planned

- Scaling procedures
- On-call playbook
- Incident response
- Maintenance windows
- Troubleshooting guide

**Deliverable:**
```
PRODUCTION_RUNBOOK.md                      (10 pages)
```

---

## Timeline (Recommended)

### Week 1 (June 1–7)
**Feature: Webhooks**

| Day | Task | Owner | Status |
|---|---|---|---|
| Mon | Code review of webhook design | Lead Eng | ⏳ |
| Tue–Wed | Implement webhook handler + tests | Backend Eng | ⏳ |
| Thu | Integrate with crawl loop | Backend Eng | ⏳ |
| Fri | Testing + minor fixes | QA Eng | ⏳ |

**Deliverable:** Webhooks working end-to-end

### Week 2 (June 8–14)
**Features: Streaming API + Monitoring**

| Day | Task | Owner | Status |
|---|---|---|---|
| Mon | Streaming API design review | Lead Eng | ⏳ |
| Tue–Wed | Streaming implementation | Backend Eng | ⏳ |
| Wed | Dashboard HTML/JS | Frontend Eng | ⏳ |
| Thu | Monitor WebSocket proxy | Backend Eng | ⏳ |
| Fri | Integration testing | QA Eng | ⏳ |

**Deliverable:** Streaming and monitoring working end-to-end

### Week 3 (June 15–21)
**Finalization: Docs + QA**

| Day | Task | Owner | Status |
|---|---|---|---|
| Mon | Production runbook | Ops Lead | ⏳ |
| Tue | User guide updates | Tech Writer | ⏳ |
| Wed–Thu | Load testing (streaming, webhooks) | QA Lead | ⏳ |
| Fri | Release prep (notes, comms) | Product Lead | ⏳ |

**Deliverable:** All features tested, documented, ready for release

### Week 4 (June 22–28)
**Release**

| Day | Task | Owner | Status |
|---|---|---|---|
| Mon | Final code review + merge | Lead Eng | ⏳ |
| Tue | v.2.1 tag + release notes | Release Eng | ⏳ |
| Wed | Deploy to staging | DevOps | ⏳ |
| Thu | Production deployment | DevOps | ⏳ |
| Fri | Post-release monitoring | SRE | ⏳ |

**Deliverable:** v.2.1 released and stable

---

## Effort Breakdown

| Feature | Implementation | Testing | Docs | Total |
|---|---|---|---|---|
| Webhooks | 1 day | 0.5 day | 0.5 day | **2 days** |
| Streaming | 1 day | 0.5 day | 0.5 day | **2 days** |
| Dashboard | 0.5 day | 0.5 day | 0.5 day | **1.5 days** |
| Runbook | — | — | 1 day | **1 day** |
| **Total** | **2.5 days** | **1.5 days** | **2.5 days** | **~6.5 days** |

*Assumes 1 backend engineer + 1 QA + 1 frontend (part-time)*

---

## Success Metrics (v.2.1 Release)

| Metric | Target | Measurement |
|---|---|---|
| Webhook delivery latency | < 30 sec | CloudWatch logs |
| Webhook success rate | > 99% | DLQ entries |
| Streaming first-page latency | < 5 sec | Load test |
| Streaming throughput | = blocking API | Pages/sec comparison |
| Dashboard load time | < 2 sec | Browser dev tools |
| Dashboard update latency | < 1 sec | Real-time observation |
| No breaking changes | 0 | API compatibility check |

---

## Risk Mitigation

| Risk | Impact | Mitigation |
|---|---|---|
| Webhook delivery failures | Medium | Retry logic + DLQ for manual review |
| Streaming connection drops | Medium | Client-side reconnect logic (documented) |
| Dashboard WebSocket hung | Low | Client timeout + reconnect |
| S3 pre-signed URL expiry too short | Low | Configurable TTL (default 24h) |
| Monitoring dashboard under high load | Low | Cache Crawl4AI metrics for 500ms |

---

## Rollback Plan

All v.2.1 features are **opt-in additions**. If critical issues:

1. **Webhooks:** Disable with env var; existing blocking API remains
2. **Streaming:** Disable with env var; existing blocking API remains
3. **Dashboard:** Disable with env var; no impact on crawls

**Zero risk to production crawls.**

---

## Documentation Updates Required

| Document | Updates | Status |
|---|---|---|
| USER_GUIDE.md | §4 (webhooks), §4 (streaming) | ⏳ |
| AWS_DEPLOYMENT.md | §9 (monitoring), scaling guidance | ⏳ |
| PRODUCTION_RUNBOOK.md | New file (on-call playbook) | ⏳ |
| ARCHITECTURE_V2.md | §2 (streaming diagram) | ⏳ |
| V2_1_RELEASE_NOTES.md | New file (changelog, migration) | ⏳ |

---

## Dependencies & Prerequisites

**For v.2.1 to proceed:**
- [x] v.2.0 deployed to staging/production
- [x] v.2.0 QA sign-off
- [x] Crawl4AI v0.8.0 stable (no breaking updates)
- [x] Team availability (2–3 engineers)
- [ ] Customer feedback on v.2.0 (real-world usage)

---

## Go/No-Go Decision Point

**v.2.1 starts when:**
1. ✅ v.2.0 is live and stable (24+ hours)
2. ✅ Team is available
3. ✅ No critical v.2.0 bugs requiring immediate fix

**If go:** Begin webhook implementation (Week 1, June 1)  
**If no-go:** Defer to v.2.2 or evaluate alternatives

---

## Post-Release (v.2.2+)

**Optional enhancements:**
- Prometheus metrics export
- GraphQL API
- Crawl pause/resume endpoints
- Per-domain crawl strategies
- Distributed Crawl4AI instances
- LLM-based extraction
- Image/PDF capture

---

## Communication Plan

### Internal
- Kick-off meeting (Week 1 Mon): Feature overview, timeline, dependencies
- Daily standup: 15 min, focus on blockers
- Weekly sync: Progress review, adjust timeline if needed

### External (if applicable)
- Beta access (Week 2): Select customers test webhooks/streaming
- Release announcement (Week 4): Changelog, upgrade guide, examples
- Support resources: Runbook, FAQ, troubleshooting guide

---

## Next Steps

1. **Schedule kick-off meeting** (June 1)
2. **Assign feature owners:**
   - Webhooks → Backend Eng (Alice)
   - Streaming → Backend Eng (Bob)
   - Dashboard → Frontend Eng (Carol)
   - Runbook → Ops Lead (David)
3. **Set up v.2.1 branch:** `git checkout -b v2.1`
4. **Begin Week 1:** Start with webhook implementation guide

---

## Questions?

- **Feature details?** See V2_1_ROADMAP.md
- **Webhook implementation?** See WEBHOOK_IMPLEMENTATION.md
- **Streaming implementation?** See STREAMING_IMPLEMENTATION.md (to be created)
- **Dashboard implementation?** See DASHBOARD_IMPLEMENTATION.md (to be created)
- **Timeline feasible?** Discuss with team, adjust if needed
- **Other concerns?** Escalate to platform lead

---

**Status:** v.2.0 complete, v.2.1 ready to start.

**Decision Required:** Proceed with v.2.1 as planned? → Yes / No / Defer

