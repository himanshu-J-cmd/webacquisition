# Egress Proxy — Issue Summary, Fixes, and Cloud Action Items

**Date:** 2026-06-08  
**Affected:** Kia OEM pipeline (`kiatechinfo.snapon.com`), all `/scrape` requests using Crawl4AI browser modes  
**Environments:** Local dev (fixed), AWS dev/prod (requires infra verification)

---

## 1. Executive summary

A recent code change (PR 23187 — environment variable / egress proxy wiring) routes **all Crawl4AI browser traffic** through the **egress-proxy** service (mitmproxy on port 8080). This introduced two separate problems:

| Environment | Symptom | Status |
|-------------|---------|--------|
| **Local** (host-run orchestrator) | Browser shows **"Not secure"** on every HTTPS site | **Fixed** — proxy disabled for local |
| **Cloud** (ECS dev/prod) | `503` + `ERR_PROXY_CONNECTION_FAILED` during `Page.goto` | **Not fixed** — egress-proxy unreachable or misconfigured |

These are **not** `ALLOWED_DOMAINS` issues. Domain policy blocks return **HTTP 403** before any browser navigation. The observed **HTTP 503** means the request passed policy checks and failed inside the browser layer.

---

## 2. What changed in the codebase

### Before (older behavior)

- Crawl4AI inside the orchestrator connected **directly** to target websites.
- `EGRESS_PROXY_URL` existed in config but was **not wired** into `BrowserConfig`.
- Only **browser-service** (Docker) used egress-proxy.

### After (current behavior — post git pull)

`orchestrator/crawl4ai_client.py` now passes `settings.egress_proxy_url` into every browser mode:

```python
proxy=self._egress_proxy_url  # wired into undetected, stealth, and default modes
```

Files involved:

- `orchestrator/crawl4ai_client.py` — passes proxy to Crawl4AI
- `orchestrator/browser_config.py` — accepts `proxy` in stealth/undetected builders
- `orchestrator/config.py` — reads `EGRESS_PROXY_URL` from environment

### Why egress-proxy exists (cloud design)

The egress-proxy (mitmproxy) provides:

- Per-domain **rate limiting** (token bucket via Redis)
- **429 detection** and temporary domain blocking
- Centralized outbound traffic control in private VPC subnets

Cloud CDK sets:

```typescript
EGRESS_PROXY_URL: `http://${egressProxyHost}:8080`   // e.g. egress-proxy.<namespace>:8080
ENVIRONMENT: 'production'
```

---

## 3. Issue A — Local "Not secure" (fixed)

### Symptom

After git pull + restart, headed Chromium opened by the Kia pipeline showed **"Not secure"** on all websites (e.g. `kiatechinfo.snapon.com`), even though the site normally has valid HTTPS.

### Root cause

Local `.env` had:

```env
EGRESS_PROXY_URL=http://localhost:8080
```

Docker runs **mitmproxy** on port 8080. mitmproxy is a **TLS-intercepting** proxy: it terminates HTTPS and re-encrypts with its own self-signed certificate. Browsers do not trust that certificate unless the mitmproxy CA is installed — hence **"Not secure"** on every site.

```
Chromium  →  localhost:8080 (mitmproxy)  →  replaces real cert  →  "Not secure"
```

### Fix applied (local only)

**`.env`**

```env
# Empty for host-run orchestrator — avoids mitmproxy TLS warnings in headed Chromium.
EGRESS_PROXY_URL=
```

**`orchestrator/config.py`** — safety validator:

```python
@model_validator(mode="after")
def resolve_local_egress_proxy(self):
    if self.environment.lower() != "local":
        return self
    url = (self.egress_proxy_url or "").strip()
    if url and ("localhost" in url or "127.0.0.1" in url):
        self.egress_proxy_url = ""
    return self
```

This validator **only** clears proxy when `ENVIRONMENT=local` and the URL points to localhost. Cloud hostnames (`egress-proxy.<namespace>`) are untouched.

### Why local does not need egress-proxy

- Host-run orchestrator uses **headed Chromium on Windows** for Kia CAPTCHA/login.
- Rate limiting and 429 blocking are cloud concerns; local dev does not need mitmproxy.
- **browser-service** in Docker still uses egress-proxy on its own path — that is independent of host-run Crawl4AI.

### Local verification

```powershell
curl http://127.0.0.1:8001/health
# → {"status":"ok", ...}

# Kia .env should point to local API:
# ORCH_HOST=http://localhost:8000
```

Restart orchestrator after `.env` changes:

```powershell
.\scripts\run-orchestrator-local.ps1
```

---

## 4. Issue B — Cloud `ERR_PROXY_CONNECTION_FAILED` (needs infra fix)

### Symptom

Pipeline against cloud dev API (`https://web-acquisition-api.dev.example.com/`) fails on login phase 1:

```json
{
  "status": "error",
  "code": 503,
  "detail": "Extraction service temporarily unavailable",
  "upstream_detail": "Crawl4AI extraction failed: ... Page.goto: net::ERR_PROXY_CONNECTION_FAILED at https://kiatechinfo.snapon.com/"
}
```

JWT auth and session creation **succeed**. Failure happens during browser `Page.goto`.

### Root cause

Chromium inside the **orchestrator ECS task** is configured to use:

```env
EGRESS_PROXY_URL=http://egress-proxy.<service-connect-namespace>:8080
```

`ERR_PROXY_CONNECTION_FAILED` means Chromium **could not connect to that proxy** — the proxy host is down, DNS is wrong, or network rules block port 8080.

This is **not**:

- Missing Kia domain in `ALLOWED_DOMAINS` (that returns **403**)
- A Kia site blocking the scraper (that would be different network errors or **531**)
- A CAPTCHA issue (page never loads; later attempts show `0 captcha tiles`)

### Expected traffic flow (cloud)

```
Kia pipeline (client PC)
    → ALB → platform-api :8000
        → orchestrator :8001
            → Crawl4AI / patchright (inside orchestrator container)
                → egress-proxy :8080 (mitmproxy)
                    → NAT Gateway → Internet → kiatechinfo.snapon.com
```

### What needs to be verified / changed (cloud)

#### 4.1 ECS service health — egress-proxy

| Check | Command / location |
|-------|-------------------|
| Task running | ECS Console → cluster → service `egress-proxy` → Running count ≥ 1 |
| Task healthy | Container health check: `curl http://127.0.0.1:8080` inside task |
| Recent crashes | ECS Events / stopped task reasons |
| Logs | CloudWatch log group `/<stack>/egress-proxy` — startup errors, Redis connection failures |

#### 4.2 Service Connect DNS

Orchestrator receives:

```typescript
EGRESS_PROXY_URL: `http://${props.egressProxyHost}:8080`
// egressProxyHost = `egress-proxy.<serviceConnectNamespace>`
```

Verify from **inside a running orchestrator task** (ECS Exec):

```bash
# DNS resolution
getent hosts egress-proxy.<namespace>

# TCP connectivity
curl -v --max-time 5 http://egress-proxy.<namespace>:8080
```

If DNS or curl fails, Service Connect registration for egress-proxy may be broken.

#### 4.3 Security groups (CDK — should already exist)

CDK defines orchestrator → egress-proxy ingress:

```typescript
// infra/lib/constructs/l3/orchestrator.ts
props.egressProxySecurityGroup.addIngressRule(
  this.serviceConstruct.securityGroup,
  ec2.Port.tcp(EGRESS_PROXY_PORT),  // 8080
  'Orchestrator can call egress proxy',
);
```

Confirm the **deployed** stack still has this rule (no manual SG drift).

#### 4.4 Redis connectivity (egress-proxy dependency)

egress-proxy uses Redis for rate-limit token buckets. If Redis is unreachable, mitmproxy may fail to start.

```typescript
// egress-proxy environment
REDIS_URL: props.redisUrl
```

Check egress-proxy logs for Redis connection errors.

#### 4.5 NAT Gateway (egress-proxy → internet)

Even after proxy connectivity is fixed, egress-proxy must reach target sites via NAT. Verify private subnet route tables point `0.0.0.0/0` to a NAT Gateway.

#### 4.6 Orchestrator task environment

Confirm the running orchestrator task has:

| Variable | Expected (cloud) |
|----------|------------------|
| `ENVIRONMENT` | `production` |
| `EGRESS_PROXY_URL` | `http://egress-proxy.<namespace>:8080` (not empty, not localhost) |
| `ALLOWED_DOMAINS` | `["*"]` in dev, or explicit list in prod |

---

## 5. Why local fix does not break cloud (and vice versa)

| Setting | Local (host orchestrator) | Cloud (ECS orchestrator) |
|---------|---------------------------|---------------------------|
| `ENVIRONMENT` | `local` | `production` |
| `EGRESS_PROXY_URL` | empty (`.env`) | `http://egress-proxy.<ns>:8080` |
| `resolve_local_egress_proxy` validator | **Runs** — clears localhost proxy | **Skipped** — keeps cloud proxy |
| Browser mode (Kia) | headed (`CRAWL4AI_HEADLESS=false`) | headless in container |
| TLS "Not secure" visible? | Yes (if proxy enabled) | No (no browser UI) |
| Needs egress-proxy? | No | **Yes** |

---

## 6. Optional code improvements (future)

These are **not required** for the local fix but may help cloud reliability:

1. **`ignore_https_errors=True`** in `BrowserConfig` when proxy is set — mitmproxy presents substitute certs; Playwright may need this for some targets in headless mode.

2. **Health check endpoint** on egress-proxy that orchestrator `/health` probes — surfaces proxy-down in API health before scrape fails.

3. **Update `AWS_DEPLOYMENT.md`** security-group table — add explicit row: `orchestrator → egress-proxy :8080` (Crawl4AI browser egress, not only browser-service).

4. **Install mitmproxy CA in orchestrator Docker image** — only needed if headed/Xvfb browsers are used in cloud with proxy enabled.

---

## 7. DevOps ticket template

Copy and send to the team managing `web-acquisition-platform-dev`:

---

**Title:** egress-proxy unreachable from orchestrator — `ERR_PROXY_CONNECTION_FAILED`

**Priority:** High — blocks all Kia `/scrape` browser flows in cloud dev

**Symptom:**

```
POST /scrape → 503
upstream: Page.goto: net::ERR_PROXY_CONNECTION_FAILED at https://kiatechinfo.snapon.com/
```

Auth (`POST /auth/token`) and session create (`POST /scrape/sessions`) succeed.

**Recent change:**

Orchestrator Crawl4AI now routes browser traffic through `EGRESS_PROXY_URL` (mitmproxy). Previously only browser-service used the proxy.

**Request:**

1. Confirm `egress-proxy` ECS service is running and healthy
2. From orchestrator task: `curl http://egress-proxy.<namespace>:8080`
3. Verify SG: orchestrator SG → egress-proxy SG on TCP 8080
4. Check egress-proxy CloudWatch logs for Redis/mitmproxy startup errors
5. Confirm NAT Gateway routes for egress-proxy subnet

**Not in scope:**

- `ALLOWED_DOMAINS` — dev uses `["*"]`; failure is 503 not 403
- Kia credentials or CAPTCHA — page never loads due to proxy failure

---

## 8. Quick diagnostic script (client-side, no CloudWatch)

Run from PowerShell against cloud API:

```powershell
$ORCH = "https://web-acquisition-api.dev.example.com"

# 1. API up?
Invoke-RestMethod "$ORCH/health"

# 2. Auth
$auth = Invoke-RestMethod "$ORCH/auth/token" -Method POST `
  -Body (@{ username="admin"; password="<password>" } | ConvertTo-Json) `
  -ContentType "application/json"
$hdrs = @{ Authorization = "Bearer $($auth.access_token)"; "Content-Type" = "application/json" }

# 3. Minimal scrape — if this fails with ERR_PROXY_CONNECTION_FAILED, proxy is broken
$body = @{
  url = "https://example.com"
  formats = @("html")
  browser_mode = "default"
  headless = $true
  cache_mode = "skip_all"
  timeout_ms = 60000
} | ConvertTo-Json -Depth 5

try {
  Invoke-RestMethod "$ORCH/scrape" -Method POST -Headers $hdrs -Body $body
  Write-Host "Scrape OK — egress proxy reachable"
} catch {
  Write-Host $_.ErrorDetails.Message
}
```

If `example.com` fails with the same proxy error, the issue is **platform infrastructure**, not Kia-specific.

---

## 9. References

| File | Purpose |
|------|---------|
| `orchestrator/crawl4ai_client.py` | Wires `EGRESS_PROXY_URL` into browser proxy |
| `orchestrator/config.py` | Local validator `resolve_local_egress_proxy` |
| `.env` / `env.local-orchestrator.example` | Local `EGRESS_PROXY_URL=` (empty) |
| `infra/lib/constructs/l3/orchestrator.ts` | Cloud `EGRESS_PROXY_URL` + SG rule |
| `infra/lib/constructs/l3/egress-proxy.ts` | mitmproxy ECS service |
| `egress_proxy/addon.py` | Rate limiting + 429 handling |
| `docker-compose.yml` | Local Docker stack (egress-proxy on :8080) |
| `docker-compose.local-orchestrator.yml` | Hybrid: Docker services + host orchestrator |

---

## 10. Summary

| Question | Answer |
|----------|--------|
| Why "Not secure" locally? | mitmproxy on `localhost:8080` replaces HTTPS certificates |
| Local fix? | `EGRESS_PROXY_URL=` empty + restart orchestrator |
| Why cloud fails? | Orchestrator browser cannot reach `egress-proxy:8080` |
| Cloud fix? | Infra: egress-proxy health, Service Connect DNS, SG, Redis, NAT |
| Is `ALLOWED_DOMAINS` the cause? | **No** — would be 403, not 503 |
| Does local fix affect cloud? | **No** — validator only runs for `ENVIRONMENT=local` + localhost URL |
