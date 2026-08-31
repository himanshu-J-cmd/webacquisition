**Last Updated:** May 15, 2026  
**Status:** Complete and production-ready

---

## Quick Navigation

### 🚀 Getting Started
- **[USER_GUIDE.md](USER_GUIDE.md)** — API reference, examples, local POC setup
- **[MIGRATION_EMAIL.md](MIGRATION_EMAIL.md)** — Developer announcement with overview and timeline

### 📐 Architecture & Design
- **[ARCHITECTURE_V2.md](ARCHITECTURE_V2.md)** — Technical specification, services, request flows, crawl frontier
- **[CRAWL4AI_REFINEMENTS.md](CRAWL4AI_REFINEMENTS.md)** — Latest upstream best practices (v0.8.0)

### 🚢 Deployment & Operations
- **[AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md)** — Step-by-step AWS deployment, scaling, monitoring, troubleshooting
- **[deploy.sh](deploy.sh)** — One-command deployment script with inline help

### 📊 Changes & Roadmap
- **[COMPLETE_CHANGES_SUMMARY.md](COMPLETE_CHANGES_SUMMARY.md)** — Comprehensive summary of all changes
- **[REFINEMENTS_APPLIED.md](REFINEMENTS_APPLIED.md)** — Detailed log of refinements applied
- **[REFINEMENTS_NEXT_STEPS.md](REFINEMENTS_NEXT_STEPS.md)** — Future roadmap (v.2.1+, v.3.0)

### 📋 Configuration
- **[.env.example](.env.example)** — Environment variables template for local development
- **[.env.deploy.example](.env.deploy.example)** — Environment variables template for AWS deployment

---

## Document Guide

### By Role

#### 👨‍💼 Product Managers
- Start: **MIGRATION_EMAIL.md** (high-level overview)
- Then: **REFINEMENTS_NEXT_STEPS.md** (future features)

#### 🔧 Backend Engineers
- Start: **ARCHITECTURE_V2.md** (design)
- Reference: **crawl4ai_client.py**, **crawl_orchestrator.py**
- Local setup: **USER_GUIDE.md** §14

#### ☁️ DevOps / SREs
- Start: **AWS_DEPLOYMENT.md**
- Reference: **deploy.sh** (automated)
- Monitoring: **AWS_DEPLOYMENT.md** §9
- Future: **REFINEMENTS_NEXT_STEPS.md** (scaling)

#### 📚 API Consumers
- Start: **USER_GUIDE.md**
- Examples: **USER_GUIDE.md** §12 (Python SDK)
- Errors: **USER_GUIDE.md** §10

#### 🔍 Code Reviewers
- Start: **COMPLETE_CHANGES_SUMMARY.md**
- Details: **REFINEMENTS_APPLIED.md**
- Architecture: **ARCHITECTURE_V2.md**

---

## Document Contents at a Glance

### ARCHITECTURE_V2.md (Technical Spec)
| Section | Purpose |
|---|---|
| Overview | v.2 vs v.1 comparison |
| Key Changes | 4 major architectural shifts |
| Five Services | Platform API, Browser Service, Egress Proxy, Orchestrator, Crawl4AI |
| Request Flows | Flow A (scrape), A' (crawl), B (browser), C (enrichment) |
| Crawl Frontier | URL queue, link discovery, pacing, resume |
| Platform Types | ScrapeRequest, CrawlRequest, ExtractedDocument |
| HTML Converters | Pluggable backend (Crawl4AI, trafilatura, readability) |
| Cache Semantics | L1/L2 cache keys, TTLs, hit behavior |
| Deployment Changes | Docker Compose, AWS CDK |
| Status Codes | Error reference (401, 409, 430, 531, 503) |
| Unchanged Features | API contract, browser behavior, security |
| Crawl4AI API Endpoints | 10 endpoints table + future expansion |
| Compliance | Licensing, containment boundary |

### AWS_DEPLOYMENT.md (Operations Manual)
| Section | Purpose |
|---|---|
| 1. Prerequisites | Toolchain, AWS account, credentials |
| 2. Architecture Overview | VPC diagram, security groups |
| 3. Pre-Deployment Checklist | 10-item checklist |
| 4. Step-by-Step Deployment | Bootstrap, build, secrets, deploy, health checks |
| 5. Environment Configuration | All env vars for all services |
| 6. Network Topology | CIDR blocks, subnets, service discovery |
| 7. IAM Permissions | Least-privilege per service |
| 8. Scaling & Capacity | Baseline sizing, auto-scaling, ElastiCache sizing |
| 9. Monitoring & Alerts | CloudWatch logs, metrics, queries |
| 10. Updating Stack | Code updates, CDK updates, version upgrades, digest pinning |
| 11. Teardown | Destroy command, data retention, cleanup |
| 12. Troubleshooting | Health checks, 503 errors, 429 blocks, domain locks, ECS Exec, cache hits |

### USER_GUIDE.md (API Reference)
| Section | Purpose |
|---|---|
| 1. Overview | Platform capabilities (scrape, crawl, browser, enrich) |
| 2. Getting Started | API key, base URL, auth |
| 3. Scraping Single Page | POST /scrape endpoint |
| 4. Crawling Multiple Pages | POST /crawl endpoint, resume semantics |
| 5. Browser Actions | POST /browser endpoint, action sequences |
| 6. Site Authentication | Pre-rendered sessions, token refresh |
| 7. LLM Enrichment | POST /enrich endpoint |
| 8. Cache Control | Cache modes (normal, skip_l1, cache_only, etc.) |
| 9. Response Formats | Markdown, HTML, JSON |
| 10. Error Reference | Status codes, error messages, remediation |
| 11. Rate Limits | Quotas, throttling (430), blocking (531) |
| 12. Python SDK Examples | Code samples for all flows |
| 13. Admin Operations | Create keys, release locks, check quotas |
| 14. Local POC | docker-compose setup, test commands |
| 15. Architecture Notes | What changed in v.2 |

### MIGRATION_EMAIL.md (Team Announcement)
| Section | Purpose |
|---|---|
| Overview | TL;DR + key selling points |
| What Changed | 4 areas: backend, orchestration, extractors, infrastructure |
| Key Files | New files, modified files, documentation updates |
| Local Development | No changes; docker-compose still works |
| Production Deployment | One-command deploy.sh |
| Migration Checklist | 10 items to validate before cutover |
| Breaking Changes | None (100% backward compatible) |
| New Features | 4 v.2-only capabilities |
| Documentation | Links to all guides |
| Rollback Plan | Safety measures and restore procedure |
| Future Expansion | v.2.1 (webhooks, streaming), v.3.0 (multi-instance, LLM) |
| Timeline | Week 1–3 roadmap |

### CRAWL4AI_REFINEMENTS.md (Upstream Review)
| Section | Purpose |
|---|---|
| Summary | 9 refinements from latest v0.8.0 docs |
| 1. Image Pinning | v0.8.0 → prevent breaking changes |
| 2. Shared Memory | 1–3 GB shm_size → prevent browser crashes |
| 3. Environment Variables | MAX_CONCURRENT_TASKS, CRAWL4AI_HOOKS_ENABLED |
| 4. Health Endpoints | /monitor/health for observability |
| 5. Available Endpoints | 10 endpoints table |
| 6. Streaming & Async | Future consideration for large crawls |
| 7. Cache Strategy | Redis hybrid for multi-instance (future) |
| 8. Webhook Support | Available but not yet implemented |
| 9. Unused Capabilities | Documentation of what's available |
| Implementation Checklist | Priority tiers (HIGH, MEDIUM, LOW) |
| Refined Configuration | Code examples |

### REFINEMENTS_APPLIED.md (Change Log)
| Section | Purpose |
|---|---|
| Overview | Summary of 9 refinements |
| 1–9 Changes | Detailed description of each refinement |
| Documentation Updates | Table of files and sections changed |
| Code Changes | Before/after snippets |
| Validation Checklist | 10-item verification list |
| Backward Compatibility | Confirmation of zero breaking changes |
| Performance Impact | Positive, neutral effects |
| Future Expansion Paths | v.2.1+ opportunities |

### REFINEMENTS_NEXT_STEPS.md (Roadmap)
| Section | Purpose |
|---|---|
| Priority: HIGH | All implemented; production-ready |
| Priority: MEDIUM | Valuable but deferred (runbook, monitoring) |
| Priority: LOW | v.2.1+ features (webhooks, streaming, hybrid caching, dashboard, timeouts, LLM, images) |
| Each Feature | Use case, implementation strategy, effort, value |
| Monitoring Alerts | CloudWatch alarms to implement |
| Testing Checklist | QA validation items |
| Rollback Safety | 5 safety measures |
| Timeline | v.2.0 (May), v.2.1 (June), v.3.0 (Q3) |

### COMPLETE_CHANGES_SUMMARY.md (Comprehensive)
| Section | Purpose |
|---|---|
| Overview | Scope and scale |
| Code Changes | 20+ files: new, modified, refinements |
| Documentation | NEW and UPDATED files |
| Features Implemented | 8 major capabilities |
| Backward Compatibility | 100% confirmed |
| Testing Coverage | Local, production, pending |
| Deployment Path | Architecture diagram |
| Risks & Mitigations | 6 risk categories |
| Performance | v.1 vs v.2 comparison |
| Cost | Resource costs and monthly estimate |
| Support & Escalation | Troubleshooting paths |
| Version Roadmap | v.2.0, v.2.1, v.3.0 |

---

## Key Decisions & Trade-offs

| Decision | Rationale | Source |
|---|---|---|
| Crawl4AI (Apache-2.0) over Firecrawl (AGPL-3.0) | Permissive licensing; no §13 concerns | ARCHITECTURE_V2.md overview |
| In-house frontier in Orchestrator | Full observability; easier to debug crawls | ARCHITECTURE_V2.md §2 |
| Pluggable HTML converters | Flow B flexibility; test different extractors | ARCHITECTURE_V2.md §3 |
| ElastiCache (prod) vs container Redis (dev) | HA, replication, failover for production | AWS_DEPLOYMENT.md §8 |
| Image pinned to v0.8.0 | Prevent unexpected upstream breaking changes | CRAWL4AI_REFINEMENTS.md §1 |
| Single Crawl4AI instance in v.2 | Sufficient for workloads; hybrid Redis for v.3 | REFINEMENTS_NEXT_STEPS.md |

---

## File Organization on Disk

```
Agentic Web Acquisition/
├── Documentation/
│   ├── ARCHITECTURE_V2.md ........................ Design spec (15 pages)
│   ├── AWS_DEPLOYMENT.md ........................ Operations manual (25 pages)
│   ├── USER_GUIDE.md ............................ API reference (20 pages)
│   ├── MIGRATION_EMAIL.md ....................... Team announcement (8 pages)
│   ├── CRAWL4AI_REFINEMENTS.md .................. Upstream review (8 pages)
│   ├── REFINEMENTS_APPLIED.md ................... Change log (10 pages)
│   ├── REFINEMENTS_NEXT_STEPS.md ................ Roadmap (12 pages)
│   ├── COMPLETE_CHANGES_SUMMARY.md ............. Comprehensive (8 pages)
│   └── DOCUMENTATION_INDEX.md ................... This file
│
├── Configuration/
│   ├── .env.example ............................. Local dev env template
│   └── .env.deploy.example ...................... AWS deployment env template
│
├── Deployment/
│   ├── deploy.sh ............................... One-command AWS deploy
│   ├── docker-compose.yml ....................... Local dev stack
│   └── infra/ .................................. AWS CDK stacks
│
├── Code/
│   ├── orchestrator/
│   │   ├── crawl4ai_client.py .................. Crawl4AI SDK wrapper (NEW)
│   │   ├── converters/ ......................... Pluggable extractors (NEW)
│   │   ├── services/crawl_orchestrator.py ..... CrawlFrontier (NEW)
│   │   ├── main.py ............................. Lifespan setup
│   │   ├── config.py
│   │   ├── routers/crawl.py .................... REWRITTEN
│   │   ├── routers/scrape.py
│   │   └── requirements.txt
│   ├── platform_api/
│   │   ├── main.py ............................. Secrets Manager bootstrap
│   │   └── services/key_store.py ............... seed() method
│   └── shared/
│       └── settings.py ......................... secrets_manager_secret_id
└── README.md ................................... Project overview
```

---

## How to Use This Index

1. **Find your role** → "By Role" section suggests starting documents
2. **Understand the scope** → Read **COMPLETE_CHANGES_SUMMARY.md**
3. **Deep dive by topic:**
   - Architecture → **ARCHITECTURE_V2.md**
   - Deployment → **AWS_DEPLOYMENT.md** + **deploy.sh**
   - API usage → **USER_GUIDE.md**
   - Future plans → **REFINEMENTS_NEXT_STEPS.md**
4. **Cross-reference** → Use links in each document to related sections

---

## Common Questions

**Q: Where do I start?**  
A: **USER_GUIDE.md** (if using the API) or **AWS_DEPLOYMENT.md** (if deploying)

**Q: How do I run it locally?**  
A: **USER_GUIDE.md** §14 (Local POC) — 5 minutes to docker-compose up

**Q: How do I deploy to AWS?**  
A: **AWS_DEPLOYMENT.md** or just run **deploy.sh** (~15–20 min)

**Q: What changed from v.1?**  
A: **ARCHITECTURE_V2.md** overview + **COMPLETE_CHANGES_SUMMARY.md**

**Q: What APIs are available?**  
A: **USER_GUIDE.md** §3–7 (scrape, crawl, browser, enrich)

**Q: How do I monitor in production?**  
A: **AWS_DEPLOYMENT.md** §9 (CloudWatch, metrics, queries)

**Q: What's next for v.2.1?**  
A: **REFINEMENTS_NEXT_STEPS.md** (webhooks, streaming, monitoring)

**Q: How is v.2 different from Firecrawl?**  
A: **MIGRATION_EMAIL.md** + **ARCHITECTURE_V2.md** §1–2

---

## Status at a Glance

| Aspect | Status | Evidence |
|---|---|---|
| **Code Implementation** | ✅ Complete | 20+ files modified/created |
| **Documentation** | ✅ Complete | 8 comprehensive guides |
| **Refinements (v0.8.0)** | ✅ Applied | 9 upgrades across configs & docs |
| **Backward Compatibility** | ✅ Verified | 100% API compatibility |
| **Local POC** | ✅ Ready | docker-compose with Crawl4AI v0.8.0 |
| **AWS Deployment** | ✅ Ready | deploy.sh + CDK stacks |
| **Testing Coverage** | ⏳ Pending | Load testing, 24h stability run |
| **Production Ready** | ✅ Yes | All critical items complete |

---

## Version History

| Date | Version | Changes |
|---|---|---|
| May 15, 2026 | v.2.0 | Full implementation, refinements, comprehensive docs |
| May 15, 2026 | v.2.0-final | Documentation index added; production ready |

---

**Ready to deploy. All documentation complete.**

For questions: See section headings in each document or contact the platform team.

