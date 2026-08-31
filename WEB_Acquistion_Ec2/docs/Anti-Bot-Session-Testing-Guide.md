# Anti-Bot Detection & Browser Session Testing Guide

**Product:** Web Acquisition Platform v2.4  
**Audience:** QA / Testing Team  
**Date:** June 2026  
**Environment:** Dev (AWS)  
**Scope:** Anti-bot detection, domain blocking, and multi-phase browser sessions (OEM login flows)

---

## 1. Purpose

This document explains how to test:

1. **Browser session flows** — create session → login/CAPTCHA (phase 1) → scrape on same tab (phase 2)
2. **Anti-bot detection** — Cloudflare/WAF/rate-limit signals that trigger **HTTP 531** and domain blocks
3. **Interactive login exemption** — anti-bot checks are relaxed during login so CAPTCHA/Cloudflare can complete
4. **Recovery** — admin domain release, new session after **410** / **503 session_lost**

---

## 2. Architecture (what testers should know)

```
Client → Platform API (dev ALB) → Orchestrator → Crawl4AI browser
                                              ↓
                                        Egress Proxy (mitmproxy)
                                              ↓
                                        Target OEM site
```

| Component | Role in anti-bot testing |
|-----------|--------------------------|
| **Platform API** | Public gateway at `ORCH_HOST`; proxies session and scrape endpoints |
| **Orchestrator** | Policy check, session registry (Redis), runs browser |
| **Egress proxy** | Inspects traffic; blocks domains on 429/WAF HTML |
| **Redis** | `scrape:session:{id}`, `domain_blocked:{domain}`, `interactive_exempt:{domain}` |

---

## 3. Prerequisites

### 3.1 Dev environment

| Variable | Value |
|----------|-------|
| `ORCH_HOST` | `https://web-acquisition-api.dev.example.com` |
| `ORCH_USERNAME` | `admin` |
| `ORCH_PASSWORD` | `<your-password>` |

Set these in your shell before running the examples below:

```bash
export ORCH_HOST="https://web-acquisition-api.dev.example.com"
export ORCH_USERNAME="admin"
export ORCH_PASSWORD="<your-password>"
```

**PowerShell:**

```powershell
$ORCH_HOST = "https://web-acquisition-api.dev.example.com"
$ORCH_USERNAME = "admin"
$ORCH_PASSWORD = "<your-password>"
```

### 3.2 Health check

```bash
curl -s "$ORCH_HOST/health"
```

**Expected:** HTTP `200` with a healthy status payload.

### 3.3 Auth (all protected tests)

Dev uses **JWT only** — no `X-API-Key` header is required.

**Step 1 — Get JWT:**

```bash
TOKEN=$(curl -s -X POST "$ORCH_HOST/auth/token" \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"$ORCH_USERNAME\",\"password\":\"$ORCH_PASSWORD\"}" \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

**PowerShell:**

```powershell
$tokenBody = @{ username = $ORCH_USERNAME; password = $ORCH_PASSWORD } | ConvertTo-Json
$TOKEN = (Invoke-RestMethod -Uri "$ORCH_HOST/auth/token" -Method POST -Body $tokenBody -ContentType "application/json").access_token
```

**Step 2 — Use token on all scrape calls:**

```
Authorization: Bearer <access_token>
Content-Type: application/json
```

---

## 4. Browser session flow (OEM login testing)

### 4.1 Three-phase pattern

| Phase | Endpoint | Key fields | Purpose |
|-------|----------|------------|---------|
| **0** | `POST /scrape/sessions` | `url`, `username`, `browser_mode`, `headless` | Reserve `session_id` + pool slot (one live session per domain+username) |
| **1** | `POST /scrape` | `session_id`, `url`, `actions`, `browser_mode: undetected` | Login, CAPTCHA, navigation |
| **1b** (optional) | `POST /scrape/sessions/{id}/authenticated` | — | Marks login complete; clears interactive exempt |
| **2** | `POST /scrape` | `session_id`, `skip_navigation: true`, `actions` | Reuse same browser tab |

### 4.2 Phase 0 — Create session

```bash
curl -s -X POST "$ORCH_HOST/scrape/sessions" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://kiatechinfo.snapon.com/",
    "username": "content26",
    "browser_mode": "undetected",
    "enable_stealth": false,
    "headless": true
  }'
```

**Expected:** `200` with `{"session_id": "<uuid>", "domain": "kiatechinfo.snapon.com", "username": "content26"}`. A second create for the same domain+username returns **409** until that session is deleted.

**Verify pool:**

```bash
curl -s "$ORCH_HOST/scrape/sessions/pool" \
  -H "Authorization: Bearer $TOKEN"
```

### 4.3 Phase 1 — Login scrape (interactive exempt ON)

```bash
curl -s -X POST "$ORCH_HOST/scrape" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://bmwtechinfo.bmwgroup.com/",
    "session_id": "<SESSION_ID>",
    "browser_mode": "undetected",
    "headless": true,
    "formats": ["html"],
    "cache_mode": "skip_all",
    "timeout_ms": 180000,
    "actions": [
      {"type": "wait", "timeout_ms": 5000}
    ]
  }'
```

**Expected during login phase:**

- Orchestrator sets `interactive_exempt:{domain}` in Redis
- Cloudflare challenge pages may appear in browser **without** immediate **531** block
- Log may show: `robots.txt redirect ignored` — **this is OK**; scrape continues

**After successful login**, call:

```bash
curl -s -X POST "$ORCH_HOST/scrape/sessions/<SESSION_ID>/authenticated" \
  -H "Authorization: Bearer $TOKEN"
```

**Expected:** `200` with `"authenticated": true`

### 4.4 Phase 2 — Same tab, no navigation

```bash
curl -s -X POST "$ORCH_HOST/scrape" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://bmwtechinfo.bmwgroup.com/tisUI/...",
    "session_id": "<SESSION_ID>",
    "skip_navigation": true,
    "browser_mode": "undetected",
    "formats": ["html"],
    "cache_mode": "skip_all",
    "timeout_ms": 120000,
    "actions": [
      {"type": "click", "selector": "#some-nav", "timeout_ms": 30000}
    ]
  }'
```

**Expected:** `200` with document content

**If `410 Gone`:** Session registry missing or browser tab closed → **create new session** and replay full flow (do not reuse same `session_id`).

### 4.5 Cleanup

```bash
curl -s -X DELETE "$ORCH_HOST/scrape/sessions/<SESSION_ID>" \
  -H "Authorization: Bearer $TOKEN"
```

---

## 5. Anti-bot detection test cases

### TC-AB-01: Domain block preflight (531 before browser)

**Setup:** Trigger a domain block on dev by scraping a site that returns WAF/429 (see TC-AB-02), or ask platform ops to confirm `domain_blocked:{domain}` exists in Redis after a failed scrape.

**Action:**

```bash
curl -s -X POST "$ORCH_HOST/scrape" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/","formats":["html"],"cache_mode":"skip_all","timeout_ms":30000}'
```

**Expected (when domain is blocked):** `531` with detail mentioning domain blocked  
**Pass criteria:** Fast failure without launching a new browser when block is already in Redis

---

### TC-AB-02: Egress proxy detects Cloudflare (live traffic)

**When:** Post-login scrape (interactive exempt **off**) hits Cloudflare challenge HTML

**Expected:**

- Egress proxy rewrites response to **531**
- Redis key `domain_blocked:{domain}` is set
- Subsequent scrapes to that domain return **531** immediately

**Pass criteria:** Block reason matches WAF type (e.g. `Cloudflare challenge form`)

---

### TC-AB-03: Interactive exempt during login (no block)

**When:** Phase 1 scrape with unauthenticated session on OEM site showing Cloudflare

**Expected:**

- Traffic passes through egress proxy
- **No** `domain_blocked:{domain}` set during login
- Redis key `interactive_exempt:{domain}` exists during phase 1

**Pass criteria:** Login/CAPTCHA can complete without **531**

---

### TC-AB-04: Upstream HTTP 429 hard stop

**When:** Target returns real HTTP 429 through proxy (post-login)

**Expected:** **531** + domain block in Redis

---

### TC-AB-05: Admin release clears block

**Action:**

```bash
curl -s -X POST "$ORCH_HOST/admin/locks/<domain>/release" \
  -H "Authorization: Bearer $TOKEN"
```

**Expected:** `204 No Content`

**Verify:** Repeat the scrape that previously returned **531** — it should no longer fail with a preflight block (may still hit WAF on the live target).

---

## 6. Session + anti-bot combined scenarios

| ID | Scenario | Steps | Expected result |
|----|----------|-------|-----------------|
| **TC-S-01** | Happy path OEM | Create session → login scrape → mark authenticated → skip_navigation scrape | All `200` |
| **TC-S-02** | 410 after restart | Create session → login → orchestrator task replaced → phase 2 with `skip_navigation` | `410` — new session required |
| **TC-S-03** | 503 session_lost | Browser dies mid-session → phase 2 | `503` or `410`, `session_lost: true` in body |
| **TC-S-04** | Block during phase 2 | Complete login → trigger WAF on data page | `531`; release via admin; new session |
| **TC-S-05** | Session TTL | Wait > `SCRAPE_SESSION_TTL_SECONDS` (default 7200s) | `410` registry missing |
| **TC-S-06** | Pool full | Create more sessions than `CRAWL4AI_MAX_BROWSER_SESSIONS` | `503` pool full |

---

## 7. HTTP status code reference (for testers)

| Code | Meaning | Retry? |
|------|---------|--------|
| **200** | Success | — |
| **403** | Policy/SSRF/permission denied | Fix URL or credentials |
| **410** | Session expired / tab gone | **New session** + full login flow |
| **429** | Acquisition pause (mandatory rest) | Wait `Retry-After` seconds |
| **503** | Browser/proxy unavailable | Retry; check `session_lost` |
| **531** | Target blocked (anti-bot/rate limit) | **No** — admin release domain, wait, new session |

**Important:** After **410** or **503** with `"session_lost": true`, do **not** retry the same `session_id`.

---

## 8. Automated verification (optional / local stack)

The scripts under `scripts/` are primarily for **local docker-compose** runs. For dev cloud testing, use the manual curl flows in sections 3–5 with `ORCH_HOST` set as above.

To run scripts against dev, set environment variables before executing:

```powershell
$env:ORCH_HOST = "https://web-acquisition-api.dev.example.com"
$env:ORCH_USERNAME = "admin"
$env:ORCH_PASSWORD = "<your-password>"
```

**Pass:** Script prints `PASS` and exits `0`.

---

## 9. Logs to monitor

| Log message | Meaning | Action |
|-------------|---------|--------|
| `robots.txt redirect ignored for <domain>` | Policy warning only | None — not a failure |
| `Anti-bot block for <domain>` | Egress detected WAF | Expect **531** on client |
| `browser session registered` | Session created | Continue phase 1 |
| `browser session authenticated` | Login phase complete | Safe for phase 2 |
| `POST /scrape HTTP/1.1" 410` | Session/tab lost | New session |
| `POST /scrape HTTP/1.1" 531` | Domain blocked | Admin release |

**CloudWatch (dev):** `/web-acquisition-platform-dev/egress-proxy-tcp`, `/orchestrator`

---

## 10. Test data (example OEM sites)

| Site | Domain | Notes |
|------|--------|-------|
| Kia Tech Info | `kiatechinfo.snapon.com` | Use `undetected`, high `timeout_ms` |
| BMW Tech Info | `bmwtechinfo.bmwgroup.com` | robots.txt redirect warning is normal |
| Nissan OEM | `nissan.oempartsonline.com` | Lower rate limits in `DOMAIN_RATE_LIMITS`; OEM scripts in `../Nissan_OEM/` |

Target domains must be allowed in the dev environment `ALLOWED_DOMAINS` policy.

---

## 11. Sign-off checklist

- [ ] Dev API healthy (`$ORCH_HOST/health` returns `200`)
- [ ] JWT auth works (`POST /auth/token` with `ORCH_USERNAME` / `ORCH_PASSWORD`)
- [ ] Session create / delete / pool status works
- [ ] Phase 1 login completes without premature **531**
- [ ] `POST .../authenticated` clears interactive exempt
- [ ] Phase 2 `skip_navigation` reuses tab (`200`)
- [ ] Domain block returns **531** preflight when blocked
- [ ] Admin release clears block; scrape succeeds again
- [ ] **410** / **session_lost** handled with new session (no blind retry)

---

*Scraping Platform - Web Acquisition Platform - Internal QA document*
