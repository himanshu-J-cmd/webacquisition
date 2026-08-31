# Enterprise Release Evidence Runbook

This runbook turns the remaining governance findings into repeatable release evidence.

## Evidence Command

Run from the repository root:

```powershell
.\scripts\security\Run-EnterpriseEvidence.ps1 -OptionalScans
```

The script writes logs under:

```text
evidence/security/<timestamp>/
```

Expected core evidence:

- `git-status.log`
- `git-diff-check.log`
- `docker-compose-integration.log`
- `infra-build.log`
- `infra-tests.log`

Optional evidence when tools are installed:

- `npm-audit.log`
- `pip-audit-orchestrator.log`
- `trivy-fs.log`
- `sbom.spdx.json`

## Production Approval Gates

Before regulated production, attach evidence for:

- External penetration test and SSRF/browser escape assessment.
- SBOM review and vulnerability-scan exceptions.
- Container image scan results.
- IaC/security-policy scan results.
- KMS key, S3 bucket policy, Redis TLS, WAF, and ALB TLS screenshots or IaC output.
- SIEM/Object Lock audit export configuration.
- Load/performance baseline.
- Privacy/legal approval.

## Load Smoke Test

After the stack is running:

```powershell
.\scripts\security\Smoke-LoadTest.ps1 -BaseUrl http://localhost:8000 -Requests 50 -Concurrency 10
```

This is not a full performance benchmark. It is a quick pre-release signal that token bootstrap and protected crawl acceptance hold under light concurrency.

## Audit Export Evidence

For local JSONL export evidence, configure:

```env
SIEM_ENDPOINT=file:///C:/path/to/audit-export.jsonl
```

For production, configure an HTTPS collector or SIEM endpoint and retain delivery logs.
