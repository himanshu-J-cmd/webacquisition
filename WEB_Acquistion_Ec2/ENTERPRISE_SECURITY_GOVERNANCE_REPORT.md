# Enterprise Security and Governance Report

Assessment date: 2026-05-17 12:53:09 -04:00  
Repository baseline commit: `90a8ca9` plus uncommitted v2.4 working-tree changes  
Scope: application code, service boundaries, Docker/Compose, AWS CDK infrastructure, tests, and documentation in this repository.  
Out of scope: deployed cloud account evidence, external penetration test, live configuration, legal opinion, production incident-response exercise, and third-party vulnerability-scan evidence.

## Executive Verdict

The v2.4 implementation materially improves the enterprise posture of Agentic Web Acquisition. The prior code-level Critical blockers have been remediated in the repository: protected route coverage is broader, production configuration now fails fast, platform-api is included in integration tests, cache payloads can be encrypted, webhooks are more replay-resistant, Docker images are more constrained, and CDK defaults are significantly stronger.

Current suitability rating: Conditional enterprise pilot ready, 8.1/10.

The solution is suitable for:

- Local development.
- Controlled enterprise pilot use.
- Internal proof-of-value deployments with approved target domains and non-regulated data.
- Pre-production security validation.

The solution should not yet be represented as fully approved for regulated enterprise production until the remaining governance gates are completed: external penetration testing, dependency/container/IaC scanning, SBOM review, immutable audit export evidence, enterprise identity integration or acceptance waiver, privacy/legal signoff, and load/performance validation.

## Verification Evidence

Application and gateway integration:

```powershell
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from test-runner
```

Result:

```text
63 passed in 22.20s
```

The Docker integration topology now includes Redis, orchestrator, platform-api, and test-runner. The previous platform-api public routing skip has been removed.

Infrastructure validation:

```powershell
cd infra
npm run build
npm test -- --runInBand
```

Result:

```text
TypeScript build succeeds
3 test suites passed, 4 tests passed
```

Repository hygiene:

```powershell
git diff --check
```

Result:

```text
No whitespace errors.
```

## Summary Assessment

| Domain | v2.4 status | Enterprise interpretation |
| --- | --- | --- |
| Identity and access | Improved. JWT/RBAC now covers crawl, scrape, authenticate, enrich, discovery, audit, and metrics gateway paths. Local JWTs now include issuer, audience, and key ID metadata. | Pilot ready. Production should integrate enterprise IdP/OIDC/SAML or formally accept local JWT risk. |
| Production config safety | Improved. Production rejects default, empty, duplicated, or short critical secrets and credentials. | Stronger startup guardrails. Needs deployment evidence. |
| Egress and SSRF | Improved. Scheme, port, embedded credential, wildcard allowlist, private address, and robots redirect controls added. | Much better. Still needs hostile-URL penetration testing and environment-level egress enforcement evidence. |
| Data protection | Improved. Scrubbed crawl documents are cached and L1/L2 can encrypt cache payloads through StorageSecurity. | Pilot ready for controlled data. Regulated workloads need KMS/S3 evidence and plaintext leakage testing. |
| Audit | Improved. HMAC chaining remains strong, route coverage is broader, and file/HTTP export sinks now exist. | Tamper-evident with export hooks. Needs SIEM/Object Lock deployment evidence for immutability. |
| Webhooks | Improved. Signatures bind timestamp, event ID, and body hash; Redis delivery/DLQ state exists. | Suitable for pilot. Managed durable queue may still be preferred for production reliability. |
| Platform gateway | Improved. Gateway tests are active and Bearer auth forwarding is verified. | Major prior blocker closed. |
| Docker/runtime | Improved. Non-root users added where practical; browser no longer defaults to `--no-sandbox`; insecure egress proxy TLS flag removed. | Better baseline. Needs image scanning and runtime profile review. |
| AWS/CDK | Improved. Redis TLS, KMS S3 buckets, WAF, optional ACM/HTTPS, disabled ECS Exec default, and corrected Crawl4AI SG topology. | Good pre-production baseline. Needs organization-specific network/IAM review. |
| Supply chain | Improved. Infra package lock, Docker context exclusions, and evidence-generation script added. | Still needs generated SBOM and vulnerability-scan evidence per release. |
| Governance | Improved docs, release evidence runbook, data governance template, and load smoke harness added. | Needs formal policy, legal, DSR, retention, and incident-response approval. |

## Remediated Prior Findings

### SEC-01: Public route controls

Status: Remediated in code.

`/scrape`, `/authenticate`, and `/enrich` now require JWT/RBAC and apply the same core controls expected of enterprise data paths: policy checks, NetworkGuard checks, PII scrubbing, audit logging, and cache hygiene. Platform-api middleware also accepts Bearer JWTs for protected proxy routes while preserving API-key behavior where appropriate.

Evidence:

- `orchestrator/routers/scrape.py`
- `orchestrator/routers/authenticate_router.py`
- `orchestrator/routers/enrich_router.py`
- `platform_api/middleware/auth.py`
- `tests/integration/test_public_api_routing.py`

Residual risk: `js_eval` remains a powerful capability and should stay admin-gated, logged, and reviewed before production enablement.

### SEC-02: Unsafe production defaults

Status: Remediated in code.

Production settings now reject default, empty, short, or duplicated JWT/HMAC/encryption secrets. Production also rejects default or empty bootstrap passwords, missing allowed domains, unauthenticated metrics, and incomplete AWS KMS configuration. Platform-api production settings require Secrets Manager or non-default admin keys.

Evidence:

- `orchestrator/config.py`
- `platform_api/config.py`
- `tests/enterprise/test_security.py`

Residual risk: actual deployed secret values still require cloud-account evidence and rotation runbooks.

### SEC-03: SSRF and policy gaps

Status: Substantially remediated in code.

NetworkGuard now rejects invalid schemes, unexpected ports, embedded credentials, loopback/private/link-local targets, and supports hostname allowlist patterns. Crawl and streaming paths run SSRF checks before policy and robots work. Robots fetching no longer follows redirects.

Evidence:

- `orchestrator/enterprise/network_guard.py`
- `orchestrator/enterprise/policy_engine.py`
- `orchestrator/routers/crawl.py`
- `tests/integration/test_security_controls.py`

Residual risk: true connect-time enforcement depends on deployed egress architecture and browser/Crawl4AI routing. A focused SSRF penetration test is still required.

### SEC-04: Encryption and cache handling

Status: Remediated for repository-managed cache paths.

L1 and L2 cache layers now support StorageSecurity-backed encrypted envelopes. Crawl cache writes store scrubbed documents rather than raw crawl documents. Tests verify plaintext PII is not written into the L1 cache artifact.

Evidence:

- `orchestrator/cache/l1_cache.py`
- `orchestrator/cache/l2_cache.py`
- `orchestrator/routers/crawl.py`
- `tests/enterprise/test_security.py`

Residual risk: production evidence must prove KMS configuration, bucket policies, plaintext artifact absence, and retention behavior.

### SEC-05: Platform-api public gateway validation

Status: Remediated.

`docker-compose.test.yml` now starts platform-api and the public routing tests are active. Tests cover JWT token creation, refresh, revoke, audit access, metrics auth behavior, protected crawl, streaming crawl, and unauthenticated scrape denial.

Evidence:

- `docker-compose.test.yml`
- `tests/integration/test_public_api_routing.py`

### SEC-06: Webhook signing and delivery state

Status: Partially remediated.

Webhook signatures now bind timestamp, event ID, and body hash. Delivery state, retry metadata, and DLQ records are persisted in Redis before asynchronous delivery.

Evidence:

- `orchestrator/services/webhook_handler.py`
- `tests/integration/test_webhooks.py`

Residual risk: Redis-backed state is an improvement but is not the same as a managed durable queue such as SQS. Production deployments should consider managed queue semantics, idempotency contracts, and monitoring for DLQ age/depth.

### SEC-07: AWS deployment hardening

Status: Substantially remediated.

CDK now enables Redis transit encryption, KMS-encrypted S3 buckets, ECS Exec disabled by default, optional ACM-backed HTTPS with HTTP redirect, default AWS-managed WAF rules on the public ALB, and a corrected Crawl4AI security-group topology that attaches ingress to the actual Crawl4AI service SG.

Evidence:

- `infra/lib/constructs/ecs-service.ts`
- `infra/lib/stacks/platform-api-stack.ts`
- `infra/lib/stacks/elasticache-stack.ts`
- `infra/lib/stacks/data-stack.ts`
- `infra/bin/app.ts`

Residual risk: organization-specific controls such as private ingress, VPC endpoints, egress allowlisting, custom WAF rules, IAM permission boundaries, logging retention, and break-glass processes still require deployment design review.

### SEC-08: Container and browser hardening

Status: Substantially remediated.

Core Dockerfiles now run as non-root users where practical. Browser Service no longer defaults to Chromium `--no-sandbox`. Egress proxy no longer defaults to insecure TLS interception behavior. Constant `FROM --platform=linux/amd64` build warnings were removed.

Evidence:

- `orchestrator/Dockerfile`
- `platform_api/Dockerfile`
- `browser_service/Dockerfile`
- `egress_proxy/Dockerfile`
- `browser_service/config.py`

Residual risk: images still need vulnerability scanning, digest pinning decisions, and runtime profile validation.

### SEC-09: Metrics exposure

Status: Remediated in code.

Orchestrator metrics now honors `METRICS_AUTH_REQUIRED`; production validation requires it to be enabled. Platform-api forwards Authorization headers to the metrics proxy path and public tests verify unauthenticated denial.

Evidence:

- `orchestrator/routers/metrics_router.py`
- `platform_api/routers/metrics_v22.py`
- `tests/integration/test_public_api_routing.py`

### SEC-10: Admin API key bootstrap

Status: Remediated for non-Secrets Manager deployments.

Platform-api can seed configured admin keys when Secrets Manager is not used and validates production key configuration.

Evidence:

- `platform_api/main.py`
- `platform_api/config.py`

Residual risk: production should prefer Secrets Manager and formal key lifecycle management.

### SEC-11: Enterprise identity maturity

Status: Improved but not complete.

Local JWT/RBAC, bcrypt migration, token refresh/revoke, brute-force reset behavior, issuer/audience enforcement, and key IDs are improved. However, the solution does not yet provide enterprise IdP integration, JWKS, asymmetric signing, key rotation, MFA, SCIM/user lifecycle, or group-to-role mapping.

Production recommendation: integrate OIDC/SAML with enterprise IdP or document a time-bound exception.

### SEC-12: Audit immutability

Status: Improved but not complete.

Audit records are tamper-evident through HMAC chaining, and the logger can now export JSONL evidence to `file://` sinks or POST records to HTTP/HTTPS SIEM collectors. Export failures are persisted as Redis records. Redis remains a writable operational store, so immutability still depends on an external append-only destination.

Production recommendation: configure `SIEM_ENDPOINT` to an append-only destination such as SIEM, CloudWatch Logs collector, or S3/Object Lock ingestion path. Store chain checkpoints outside Redis.

### SEC-13: PII governance

Status: Improved route coverage, governance still required.

PII scrubbing is applied more consistently across routes, and a data governance approval template now exists. The classifier remains pattern-based, so formal privacy governance remains required for regulated use.

Production recommendation: define approved domains, legal basis, retention, DSR export/delete, legal hold, tenant-specific handling modes, and higher-recall DLP/NER where needed.

### SEC-14: Documentation and release evidence

Status: Remediated.

README and v2.4 summary now reflect the current implementation and avoid unsupported blanket production-ready claims.

Evidence:

- `README.md`
- `V2.4_SECURITY_HARDENING_SUMMARY.md`
- `START_HERE.md`
- `RUN_LOCAL_NO_DOCKER.md`
- `governance/ENTERPRISE_RELEASE_EVIDENCE.md`
- `governance/DATA_GOVERNANCE_TEMPLATE.md`

## Current Open Findings

### GOV-01 High: External security validation is still required

Repository tests pass, but no external penetration test or adversarial SSRF/browser escape assessment has been performed.

Required before regulated production:

- Focused SSRF test against crawl, scrape, authenticate, webhook, robots, redirects, DNS rebinding, and Browser Service paths.
- Browser sandbox and container escape review.
- AuthN/AuthZ bypass testing.
- Webhook replay and spoofing test.

### GOV-02 High: Supply-chain evidence is incomplete

The repo now has stronger Docker practices, a root `.dockerignore`, an infra package lock, and `scripts/security/Run-EnterpriseEvidence.ps1` to collect repeatable release evidence. There is still no stored SBOM, dependency scan, container scan, or IaC scan evidence for a specific release.

Required before regulated production:

- SBOM generation for Python, Node/CDK, and container images.
- Dependency vulnerability scan.
- Container image vulnerability scan.
- IaC/security-policy scan.
- A documented exception process for accepted CVEs.

### GOV-03 Medium: Immutable audit export requires deployment evidence

The HMAC audit chain is tamper-evident and audit export hooks now exist, but production-grade immutability depends on configuring an external append-only destination and retaining delivery evidence.

Required before regulated production:

- Append-only SIEM or S3 Object Lock target.
- External chain checkpoints.
- Retention and legal hold policy.
- Alerting on chain verification failures.

### GOV-04 Medium: Enterprise identity integration remains future work

The local JWT system is acceptable for controlled pilots and now validates issuer/audience metadata, but enterprises typically require OIDC/SAML, MFA, group mapping, and key rotation.

Required for broad enterprise deployment:

- OIDC/SAML integration.
- JWKS/asymmetric signing if local JWT remains.
- Key rotation controls.
- User lifecycle and role governance.

### GOV-05 Medium: Privacy and data governance need formal approval

The platform has technical PII scrubbing and a data governance template, but privacy compliance cannot be proven by regex controls alone.

Required before regulated production:

- Data classification.
- Approved-domain workflow.
- DSR export/delete process.
- Retention schedule.
- Legal/privacy approval.
- Customer or tenant-specific data-processing terms.

### GOV-06 Medium: Performance and resilience evidence is not yet complete

Integration tests validate correctness, not scale or resilience. A lightweight authenticated smoke-load harness now exists at `scripts/security/Smoke-LoadTest.ps1`.

Required before scale:

- Load test for expected page volume, concurrency, cache pressure, and webhook delivery volume.
- Redis failover behavior.
- Backpressure and rate-limit tests.
- Observability dashboards and alert thresholds.

## Enterprise Control Matrix

| Control domain | Current v2.4 status | Production suitability |
| --- | --- | --- |
| Authentication/RBAC | Broad route coverage with JWT/RBAC plus issuer/audience/key-id metadata. | Pilot ready; IdP integration recommended for production. |
| Secrets management | Production fail-fast checks and platform key validation. | Strong code baseline; deployment evidence required. |
| Egress/SSRF | Stronger application guardrails. | Needs pen test and environment-level egress proof. |
| Data protection | Scrubbed/encrypted cache paths and KMS primitives. | Needs KMS/S3 evidence and plaintext artifact tests in target env. |
| Audit | HMAC tamper evidence plus file/HTTP export hooks. | Needs immutable external sink evidence for regulated production. |
| Webhooks | Replay-resistant signatures and Redis delivery state. | Pilot ready; managed durable queue preferred for production. |
| Observability | Health and metrics with auth controls. | Needs dashboards, alerts, and incident runbooks. |
| Infrastructure | CDK hardened for Redis TLS, KMS, WAF, optional HTTPS, SG topology. | Needs org-specific review and deployment evidence. |
| Containers | Non-root and safer browser defaults. | Needs image scans and runtime policy validation. |
| Supply chain | Infra lockfile, cleaner builds, and evidence script. | Needs generated SBOM and scan evidence per release. |
| Governance | Better docs, templates, and explicit release gates. | Needs formal privacy/security approvals. |

## Go-Live Decision

Recommended decision: approve for enterprise pilot, defer regulated production approval.

Pilot conditions:

1. Use approved target domains only.
2. Set `ENVIRONMENT=production` only with real 32+ character distinct secrets, non-default bootstrap passwords, `METRICS_AUTH_REQUIRED=true`, and configured `ALLOWED_DOMAINS`.
3. Prefer `KMS_BACKEND=aws_kms` with a customer-managed KMS key.
4. Deploy with ACM HTTPS and WAF enabled.
5. Restrict platform ingress and service egress according to enterprise network policy.
6. Configure `SIEM_ENDPOINT` and forward audit records to an enterprise-controlled append-only log destination.
7. Run a focused security test before using sensitive or regulated data.

## Final Suitability Statement

v2.4 closes the major code-level blockers from the prior enterprise security and governance review. The platform is now a credible enterprise pilot candidate with substantially better control coverage and test evidence. It remains conditionally suitable, not unconditionally production approved, because several enterprise guarantees depend on external validation and deployed-environment evidence rather than repository code alone.
