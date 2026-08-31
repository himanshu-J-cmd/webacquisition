# v2.2 API Contract Decision Matrix

## Question 1: Endpoint Paths

### Option A: Keep v2.1 Paths (Current)
```
POST /crawl              → Start crawl
GET /crawl/{job_id}      → Get status
DELETE /crawl/{job_id}   → Cancel crawl
POST /api/discover       → Start discovery
GET /api/discover/{id}   → Get discovery status
```

**Pros:**
- No breaking changes to v2.1 clients
- Simpler migration path
- Backward compatible

**Cons:**
- Inconsistent: `/crawl` vs `/api/discover`
- Doesn't signal v2.2 as new API version

---

### Option B: Standardize to /api/* (Recommended for v2.2)
```
POST /api/v1/crawl              → Start crawl
GET /api/v1/crawl/{job_id}      → Get status
DELETE /api/v1/crawl/{job_id}   → Cancel crawl
POST /api/v1/discover           → Start discovery
GET /api/v1/discover/{id}       → Get discovery status
POST /api/v1/audit/logs         → Get audit trail
GET /api/v1/metrics             → Prometheus metrics
```

**Pros:**
- Consistent API structure
- Allows v1 paths to coexist (deprecation path)
- Signals v2.2 as distinct API version
- Future-proof for v3 without breaking

**Cons:**
- Breaking change for v2.1 clients
- URL migration required

---

### Recommendation
**Option B (/api/v1/*) with v2.1 path deprecation**

Rationale:
- v2.1 was never released as production stable (was marked as enterprise-ready but untested)
- v2.2 is first "truly production" release
- Enterprise API structure is standard in industry
- Easy to support both in main.py with router aliasing:
```python
# Backward compat
app.include_router(crawl.router, prefix="/crawl", tags=["crawl-v2.1-deprecated"])

# New v2.2 API
app.include_router(crawl.router, prefix="/api/v1/crawl", tags=["crawl"])
```

---

## Question 2: Authentication Scheme

### Option A: API Key Only (Current v2.1)
```bash
curl -H "X-API-Key: sk_..." http://localhost:8000/crawl
```

**Pros:**
- Simple, stateless
- No token refresh needed
- Works with simple shell scripts

**Cons:**
- Not suited for multi-user/multi-role
- Keys stored in plain Redis (low security)
- No permission granularity
- Doesn't leverage AuthEngine (wasted work)

---

### Option B: JWT Only (Recommended for v2.2)
```bash
TOKEN=$(curl -X POST /auth/token -d '{"username":"user","password":"pass"}')
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/crawl
```

**Pros:**
- Multi-user, multi-role via RBAC
- Token expiration + refresh
- Stateless (no session store needed)
- Leverages AuthEngine (implements planned feature)
- Industry standard for APIs
- Audit trail on auth events
- Supports service accounts for CI/CD

**Cons:**
- Requires token management (create, refresh, revoke)
- Slightly more complex client code

---

### Option C: Both (Backward Compat)
- `/api/v1/crawl` requires JWT
- Deprecated `/crawl` path still accepts API keys
- Transition period: 2-3 releases

**Pros:**
- No breaking changes for existing clients
- Clear migration path

**Cons:**
- More complex implementation (two auth paths)
- Confusing for new users (which to use?)
- Maintenance burden

---

### Recommendation
**Option B (JWT Only for v2.2)**

Rationale:
- v2.1 was never released, no production clients to break
- Enterprise platform should have proper auth from day one
- AuthEngine is now implemented and safe (HS256)
- RBAC is critical for multi-tenant compliance (GDPR, audit trails)
- Simplest maintenance long-term

Migration path for anyone using v2.1-alpha:
```
v2.1 clients: use X-API-Key → migrate to POST /auth/token before v2.2
v2.1 service accounts → become JWT service accounts
```

---

## Question 3: v2.1 Features (Streaming, Webhooks, Dashboard)

### Option A: Postpone (Current State)
- Don't mount `/api/crawl` v2.1 endpoints
- Remove dashboard static files
- Document as "not in v2.2, planned for v2.3"
- Users: use v2.0 `/crawl` blocking endpoint

**Pros:**
- Reduces v2.2 scope
- Focus on security integration

**Cons:**
- Large jobs can't be async
- No real-time updates
- Feels like regression vs. v2.1 claims

---

### Option B: Revive (Scope Increase)
- Fix crawl_v21.py parameter injection
- Wire WebhookHandler into routes
- Re-mount monitor_router with proper ctx injection
- Integrate streaming with encryption/PII scrubbing
- Integrate dashboard

**Pros:**
- Complete v2.1 feature set + security
- True "v2.2 = v2.1 + enterprise"

**Cons:**
- 1-2 weeks additional work
- More testing required
- More complexity in crawl paths

---

### Option C: Deprecate Explicitly (Recommended for v2.2)
- Don't implement v2.1 features in v2.2
- Document clearly: "v2.2 focuses on security; v2.1 streaming/webhooks will return in v2.3"
- Issue: large crawls must be split into smaller jobs
- Workaround: `max_pages: 50` + multiple jobs

**Pros:**
- Clear scope boundary
- Honest about priorities (security first)
- Smaller v2.2 release, faster to market
- Don't support untested features

**Cons:**
- Requires client code changes for large crawls
- Async operations not available

---

### Recommendation
**Option C (Deprecate v2.1 features for v2.2)**

Rationale:
- v2.1 streaming/webhooks/dashboard were complex and untested in production
- v2.2 focus: "security-hardened crawling" not "feature-complete"
- Safer to ship smaller, well-tested feature set
- Can add streaming back in v2.3 with better integration
- Reduces v2.2 complexity and testing burden

Documented guidance:
```
v2.2: Secure, single-job crawling with policy/SSRF/PII/audit/encryption
v2.3: Add back async streaming with security integrated
v2.4: Add webhooks back
```

---

## Summary: Recommended v2.2 API Contract

| Decision | Choice | Reason |
|----------|--------|--------|
| Paths | `/api/v1/*` | Consistent, future-proof, allows v2.1 deprecation |
| Auth | JWT only | Required for RBAC, enterprise-ready, stateless |
| Features | Deprecate streaming/webhooks | Smaller scope, security focus, faster to market |
| Backward Compat | No (v2.1 was pre-release) | No production impact, clear v2.2 as new version |

---

## Implementation Checklist for Chosen Contract

- [ ] Add router with `/api/v1/` prefix for all new endpoints
- [ ] Initialize AuthEngine in app startup
- [ ] Add /auth/token, /auth/refresh, /auth/revoke endpoints
- [ ] Create JWT middleware: `get_current_user()`
- [ ] Create permission check decorator: `@require_permission(Permission.CRAWL_WRITE)`
- [ ] Gate /api/v1/crawl with `crawl:write` permission
- [ ] Gate /api/v1/discover with `crawl:write` permission
- [ ] Gate /api/v1/audit/logs with `audit:read` permission
- [ ] Update README to document /api/v1/* paths and JWT auth
- [ ] Update README to note streaming/webhooks postponed to v2.3
- [ ] Update health endpoint to advertise actual /api/v1/* features
- [ ] Create migration guide for v2.1 alpha users
