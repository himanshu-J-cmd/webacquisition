Enterprise-oriented web acquisition platform built around Crawl4AI, FastAPI, Redis, and AWS CDK infrastructure.

Status: v2.4 security hardening implemented and integration-tested. The codebase is suitable for local development and controlled enterprise pilot use. Regulated production deployment still requires the operational gates listed in [V2.4_SECURITY_HARDENING_SUMMARY.md](V2.4_SECURITY_HARDENING_SUMMARY.md).

License: PROPRIETARY (Web Acquisition Platform)

Last updated: May 17, 2026

## What v2.4 Adds

v2.4 implements the remediation plan from [ENTERPRISE_SECURITY_GOVERNANCE_REPORT.md](ENTERPRISE_SECURITY_GOVERNANCE_REPORT.md):

- Consistent JWT/RBAC controls on public data routes: crawl, scrape, authenticate, enrich, discovery, audit, and metrics gateway paths.
- Production startup validation for unsafe secrets, empty/default credentials, missing domain allowlists, metrics exposure, and KMS configuration.
- Stronger SSRF and policy checks, including scheme/port validation, embedded credential rejection, wildcard allowlists, robots.txt guardrails, and redirect avoidance.
- Scrubbed/encrypted cache payloads for L1/L2 cache paths.
- Replay-resistant webhook signatures with event IDs, body hashes, Redis delivery state, retry metadata, and DLQ records.
- Platform API included in Docker integration testing; public gateway routing tests are no longer skipped.
- Hardened Docker images with non-root users where feasible and removal of default Chromium `--no-sandbox`.
- CDK hardening for Redis transit encryption, KMS-encrypted S3 buckets, disabled ECS Exec by default, and more explicit egress behavior.

## Current Test Evidence

```powershell
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from test-runner
```

Expected result:

```text
63 passed in 22.20s
```

The test stack now starts Redis, orchestrator, platform-api, and the test runner.

CDK/infra validation:

```powershell
cd infra
npm run build
npm test -- --runInBand
```

Expected result:

```text
TypeScript build succeeds
3 test suites passed, 4 tests passed
```

## Quick Start

For local development, make sure your `.env` does not set `ENVIRONMENT=production` unless all production secrets and controls are configured. A simple local `.env` can look like this:

```env
ENVIRONMENT=local
REDIS_URL=redis://redis:6379
JWT_SECRET_KEY=local-only-jwt-secret-32-chars-min
JWT_ISSUER=agentic-web-acquisition
JWT_AUDIENCE=agentic-web-acquisition-api
JWT_KEY_ID=local-hs256-v1
HMAC_SECRET=local-only-hmac-secret-32-chars-min
ENCRYPTION_KEY=local-only-encryption-key-32-chars
OPERATOR_PASSWORD=password
ADMIN_PASSWORD=admin-password
ALLOWED_DOMAINS=[]
SIEM_ENDPOINT=
ADMIN_API_KEYS=[]
```

Copy `.env.example` to `.env` and adjust `ALLOWED_DOMAINS` / API keys before starting.

Start the stack:

```powershell
docker compose up --build
```

**Browser session persistence (login / CAPTCHA flows):** clients call `POST /scrape/sessions` on platform-api (`:8000`), then `POST /scrape` with the same `session_id`; phase 2 sets `skip_navigation: true` so the tab is reused. The `session_id` is registered in **Redis** (`scrape:session:{id}`, TTL `SCRAPE_SESSION_TTL_SECONDS`) so it survives orchestrator restarts; the live browser tab remains in-process until restart. Optional disk cookies: set `CRAWL4AI_USER_DATA_DIR=/data/crawl4ai-profile` in `.env` (volume is pre-mounted). OEM scripts (e.g. `Kia_OEM/login.py`) use `ORCH_HOST=http://localhost:8000` — see `Kia_OEM/.env.example`.

Get a JWT through the public gateway:

```powershell
$token = (Invoke-RestMethod -Method Post http://localhost:8000/auth/token `
  -ContentType "application/json" `
  -Body '{"username":"operator","password":"password"}').access_token
```

Start a protected crawl:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/crawl `
  -Headers @{ Authorization = "Bearer $token" } `
  -ContentType "application/json" `
  -Body '{"seed_url":"https://example.com","max_pages":3}'
```

Stream crawl results as NDJSON:

```powershell
curl.exe -N -X POST http://localhost:8000/crawl `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  -d "{\"seed_url\":\"https://example.com\",\"max_pages\":3,\"stream\":true}"
```

Read audit logs:

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/audit/logs `
  -Headers @{ Authorization = "Bearer $token" }
```

## Public API

Authentication:

- `POST /auth/token`
- `POST /auth/refresh`
- `POST /auth/revoke`

Crawling and extraction:

- `POST /crawl` - requires `crawl:write`
- `GET /crawl/{job_id}` - requires `crawl:read`
- `DELETE /crawl/{job_id}` - requires `crawl:write`
- `POST /scrape` - requires `crawl:write`
- `POST /authenticate` - requires `crawl:write`
- `POST /enrich` - requires `export:write`
- `POST /api/discover` - requires `crawl:write`
- `GET /api/discover/{job_id}` - requires `crawl:read`
- `GET /api/discover/{job_id}/results` - requires `crawl:read`

Audit and metrics:

- `GET /api/v1/audit/logs` - requires `audit:read`
- `GET /api/v1/audit/verify` - requires `audit:read`
- `GET /api/v1/metrics` - requires platform authentication externally; orchestrator auth depends on `METRICS_AUTH_REQUIRED`
- `GET /health`

## Required Production Configuration

When `ENVIRONMENT` is not local/test/dev, startup now fails unless:

- `JWT_SECRET_KEY`, `HMAC_SECRET`, and `ENCRYPTION_KEY` are each non-default, distinct, and at least 32 characters.
- `JWT_ISSUER`, `JWT_AUDIENCE`, and `JWT_KEY_ID` are configured.
- `OPERATOR_PASSWORD` and `ADMIN_PASSWORD` are non-empty and non-default, unless default credentials are explicitly allowed.
- `ALLOWED_DOMAINS` is configured.
- `METRICS_AUTH_REQUIRED=true`.
- `KMS_KEY_ID` is set when `KMS_BACKEND=aws_kms`.
- Platform API uses Secrets Manager or non-default admin API keys.

Recommended production-only settings:

```env
ENVIRONMENT=production
JWT_SECRET_KEY=<random-32+-character-secret>
JWT_ISSUER=agentic-web-acquisition
JWT_AUDIENCE=agentic-web-acquisition-api
JWT_KEY_ID=<rotatable-key-id>
HMAC_SECRET=<different-random-32+-character-secret>
ENCRYPTION_KEY=<different-random-32+-character-secret>
OPERATOR_PASSWORD=<strong-bootstrap-password>
ADMIN_PASSWORD=<strong-bootstrap-password>
ALLOWED_DOMAINS=["*.approved-domain.example"]
METRICS_AUTH_REQUIRED=true
KMS_BACKEND=aws_kms
KMS_KEY_ID=<aws-kms-key-arn>
SIEM_ENDPOINT=<https-siem-collector-or-file-url>
USE_SECRETS_MANAGER=true
SECRETS_MANAGER_SECRET_ID=<platform-api-secret-id>
```

## Security Controls

- JWT authentication with role-based permissions, issuer/audience validation, and key IDs.
- bcrypt password hashing with SHA-256 legacy migration on login.
- Brute-force tracking with failed-attempt reset after successful login.
- Policy engine with allowlist and robots.txt support.
- SSRF guard for private, loopback, link-local, invalid schemes, unexpected ports, and embedded credentials.
- PII scrubbing for emails, phone numbers, cards, IBANs, and IP addresses.
- AES-GCM document encryption through local or AWS KMS-backed envelope encryption.
- HMAC-chained audit log with recomputed entry verification.
- Replay-resistant HMAC webhooks with timestamp, event ID, and body hash.
- Scrubbed/encrypted L1/L2 cache payloads.

## Enterprise Gates Still Required

The repository contains stronger defaults and tests, but these activities are still external release gates:

- External penetration test and focused SSRF/browser escape testing.
- Dependency, container, and IaC vulnerability scanning with stored evidence.
- SBOM generation and review using [governance/ENTERPRISE_RELEASE_EVIDENCE.md](governance/ENTERPRISE_RELEASE_EVIDENCE.md).
- Legal/privacy review for target domains and data-processing purposes.
- SIEM or append-only audit export evidence in the deployment environment.
- Load/performance baseline for intended production scale; a smoke harness is available at `scripts/security/Smoke-LoadTest.ps1`.

## Documentation

Primary current documents:

- [V2.4_SECURITY_HARDENING_SUMMARY.md](V2.4_SECURITY_HARDENING_SUMMARY.md)
- [ENTERPRISE_SECURITY_GOVERNANCE_REPORT.md](ENTERPRISE_SECURITY_GOVERNANCE_REPORT.md)
- [START_HERE.md](START_HERE.md)
- [RUN_LOCAL_NO_DOCKER.md](RUN_LOCAL_NO_DOCKER.md)
- [USER_GUIDE.md](USER_GUIDE.md)
- [PRODUCTION_RUNBOOK.md](PRODUCTION_RUNBOOK.md)

Older v2.1/v2.2/v2.3 documents are retained as historical implementation notes.

## AWS Deployment

```powershell
cd infra
cdk deploy --all
```

For HTTPS, pass an ACM certificate ARN:

```powershell
cdk deploy --all -c platformCertificateArn=<acm-certificate-arn>
```

The public ALB attaches AWS-managed WAF rules by default. Before production, review the generated infrastructure against your organization's standards for TLS, WAF, private networking, Redis TLS, egress restrictions, IAM, logging, and incident response.

## License

PROPRIETARY AND CONFIDENTIAL

This software is the exclusive property of the Platform and its affiliates. It is protected by copyright law and international treaties. Unauthorized reproduction, distribution, disclosure, reverse engineering, or use of this software, in whole or in part, without prior written consent is strictly prohibited.
