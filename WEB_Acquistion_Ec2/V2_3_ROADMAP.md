# v2.3 Roadmap — Streaming, Webhooks, KMS Integration

**Version:** v2.3.0  
**Estimated Duration:** 3-4 weeks  
**Target Release:** June 2026  
**Status:** ✅ Complete (May 17, 2026)

---

## Overview

v2.3 implements the three major features postponed from v2.1 and v2.2:

1. **Real-Time Streaming** — NDJSON streaming for crawl result delivery
2. **Webhooks** — Async job completion notifications with HMAC signatures
3. **KMS Integration** — AWS KMS / HashiCorp Vault for key management
4. **Security Hardening** — bcrypt password hashing, S3 encrypted storage

---

## Feature 1: Real-Time Streaming

### What It Does
Clients can request `stream=true` on `/crawl` and receive results as NDJSON (newline-delimited JSON) as each page completes, instead of waiting for the entire job to finish.

### Architecture
```
Client sends POST /crawl with stream=true
  ↓
start_crawl() acquires domain lock
  ↓
_run_crawl_streaming() begins async generator
  ↓
For each URL from frontier:
  ├─ Check L1 cache (yield cached result)
  ├─ Fetch from Crawl4AI (yield result)
  ├─ Discover & enqueue links
  ├─ Respect per_domain_delay_ms
  └─ Yield NDJSON line to client
  ↓
Finally: Yield summary line with counts & duration
  ↓
StreamingResponse with media_type="application/x-ndjson"
```

### Response Format
Each line is valid JSON terminating with `\n`:

**Page Result:**
```json
{"page": 1, "url": "https://example.com", "status": "ok", "cached": false, "markdown": "# Page\n...", "html": "<html>..."}
```

**Error:**
```json
{"page": 2, "url": "https://example.com/error", "status": "error", "error": "Connection timeout"}
```

**Summary (final):**
```json
{"completed": true, "job_id": "crawl-abc123", "pages_fetched": 5, "pages_failed": 1, "duration_seconds": 42}
```

### Implementation Plan
1. Update `CrawlRequest` to include `stream: bool = False`
2. Create `_run_crawl_streaming()` async generator in `routers/crawl.py`
3. Return `StreamingResponse(media_type="application/x-ndjson")` when `stream=True`
4. Implement per-page result yielding with error handling
5. Add streaming integration tests

### Files to Create/Modify
- `orchestrator/routers/crawl.py` — Add `_run_crawl_streaming()` generator
- `orchestrator/routers/crawl_streaming_v23.py` — New streaming endpoint (optional)
- `tests/integration/test_streaming.py` — Streaming tests

---

## Feature 2: Webhooks

### What It Does
Crawl requests can specify a `webhook_url` and optional `webhook_secret`. When the job completes, the orchestrator POSTs a signed payload to the webhook with results and an S3 presigned URL to the crawl data.

### API Contract

**Request:**
```json
POST /crawl
{
  "seed_url": "https://example.com",
  "webhook_url": "https://client.example.com/callbacks/crawl-done",
  "webhook_secret": "sk-webhook-secret-abc123",
  "async": true
}
```

**Response (202 Accepted):**
```json
{
  "job_id": "crawl-abc123def456",
  "status": "queued",
  "webhook_url": "https://client.example.com/callbacks/crawl-done"
}
```

**Webhook Payload (POST to callback URL):**
```
Headers:
X-Crawl-Signature: v1=sha256-hmac-here
X-Crawl-Timestamp: 2026-06-01T15:30:45Z

Body:
{
  "event": "crawl.completed",
  "job_id": "crawl-abc123",
  "timestamp": "2026-06-01T15:30:45Z",
  "duration_seconds": 3847,
  "result": {
    "pages_fetched": 427,
    "pages_failed": 3,
    "cache_hits": 123,
    "results_s3_url": "https://bucket.s3.amazonaws.com/crawl-abc123/results.json?X-Amz-Signature=...",
    "results_s3_expires_at": "2026-06-02T15:30:45Z"
  }
}
```

### Implementation Plan
1. Update `CrawlRequest` to include `webhook_url`, `webhook_secret`, `async`
2. Create `WebhookDeliveryQueue` service (Redis-backed)
3. After `_run_crawl()` completes, enqueue webhook delivery
4. Implement background worker to process webhook queue
5. Add retry logic with exponential backoff (max 5 attempts)
6. Add dead-letter queue for failed deliveries
7. Create webhook signature verification helpers
8. Add webhook integration tests

### Files to Create/Modify
- `orchestrator/services/webhook_handler.py` — Webhook delivery (already exists, enhance)
- `orchestrator/services/webhook_queue.py` — New queue service
- `orchestrator/routers/crawl.py` — Add webhook dispatch on completion
- `orchestrator/routers/webhooks_v23.py` — Webhook management endpoints (optional)
- `tests/integration/test_webhooks.py` — Webhook delivery tests

### Webhook Management Endpoints (Optional)
```
POST /api/v1/webhooks/verify
  Body: {"url": "...", "secret": "..."}
  Returns: 200 if reachable
  
GET /api/v1/webhooks/deliveries/{job_id}
  Returns: list of delivery attempts (status, timestamp, error)
  
POST /api/v1/webhooks/deliveries/{job_id}/retry
  Manually retry failed webhook delivery
```

---

## Feature 3: KMS Integration

### What It Does
Move encryption key management from hardcoded env vars to AWS KMS, HashiCorp Vault, or Azure Key Vault. Support key rotation, audit logging of key access, and automatic key encryption.

### Architecture
```
Current (v2.2):
  ENCRYPTION_KEY=hardcoded-32-char-string
  → StorageSecurity._derive_key() uses static salt

New (v2.3):
  KMS_BACKEND=aws_kms | vault | azure_keyvault
  KMS_KEY_ID=arn:aws:kms:us-east-1:...
  VAULT_ADDR=https://vault.company.com
  
  → KMSClient.decrypt_data_key() retrieves ephemeral key
  → Each encryption uses a unique data key
  → Master key stays in KMS (never exported)
```

### AWS KMS Implementation
1. Customer provides KMS key ARN in `KMS_KEY_ID`
2. App calls `kms.decrypt()` with encrypted data key envelope
3. KMS returns plaintext data key (valid for <1 hour)
4. Use data key for AES-256-GCM encryption
5. Store envelope (encrypted data key + IV) alongside ciphertext

### HashiCorp Vault Implementation
1. App authenticates to Vault with K8s JWT or IAM role
2. Requests `transit/encrypt/crawl-data` endpoint
3. Vault encrypts plaintext
4. Store ciphertext; key material never leaves Vault

### Implementation Plan
1. Create `orchestrator/kms/` package:
   - `base.py` — Abstract KMSClient interface
   - `aws_kms.py` — AWS KMS implementation
   - `vault.py` — HashiCorp Vault implementation
   - `azure_keyvault.py` — Azure Key Vault implementation

2. Update `StorageSecurity`:
   - Accept optional `kms_client` parameter
   - Use KMS for key derivation (AWS) or direct encryption (Vault)
   - Fall back to local key for development

3. Update `OrchestratorSettings`:
   - `kms_backend` option: "local" | "aws_kms" | "vault" | "azure"
   - Backend-specific config (key IDs, endpoints, auth)

4. Update `main.py` lifespan:
   - Initialize appropriate KMS client
   - Test KMS connectivity on startup
   - Log key access events

5. Create KMS integration tests:
   - Mock AWS KMS responses
   - Mock Vault responses
   - Test key rotation
   - Test fallback to local key

### Files to Create/Modify
- `orchestrator/kms/__init__.py`
- `orchestrator/kms/base.py`
- `orchestrator/kms/aws_kms.py`
- `orchestrator/kms/vault.py`
- `orchestrator/kms/azure_keyvault.py`
- `orchestrator/enterprise/storage_security.py` — Integrate KMS
- `orchestrator/config.py` — Add KMS settings
- `orchestrator/main.py` — Initialize KMS client
- `tests/integration/test_kms_*.py` — KMS tests

---

## Additional Hardening: bcrypt & S3 Storage

### bcrypt Password Hashing
**Current (v2.2):** SHA-256 single-pass (weak)  
**New (v2.3):** bcrypt with cost factor 12

```python
# Old
hashlib.sha256(password.encode()).hexdigest()

# New
import bcrypt
bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12))
```

Update:
- `orchestrator/routers/auth_v22.py` — Hash login passwords with bcrypt
- `orchestrator/services/in_memory_store.py` — Verify bcrypt hashes

### S3 Encrypted Storage Backend
**Current (v2.2):** Encryption computed but not stored  
**New (v2.3):** Store encrypted documents to S3 with KMS-encrypted keys

Update:
- `orchestrator/services/result_store.py` — Store encrypted blobs to S3
- `orchestrator/enterprise/storage_security.py` — Generate envelope encryption

---

## Implementation Order

### Phase 1: Streaming (1 week)
1. Add `stream` flag to `CrawlRequest`
2. Implement `_run_crawl_streaming()` generator
3. Return `StreamingResponse` when `stream=True`
4. Add streaming tests
5. Document in README

### Phase 2: Webhooks (1.5 weeks)
1. Enhance `WebhookHandler` service
2. Add webhook queue (Redis-backed)
3. Implement background delivery worker
4. Add retry + dead-letter queue
5. Add webhook management endpoints
6. Add webhook tests
7. Document webhook delivery contract

### Phase 3: KMS (1 week)
1. Create KMS client abstraction
2. Implement AWS KMS backend
3. Implement Vault backend (optional)
4. Integrate into `StorageSecurity`
5. Update config and lifespan
6. Add KMS tests
7. Document KMS setup

### Phase 4: Hardening (0.5 weeks)
1. Add bcrypt to requirements
2. Update password hashing logic
3. Update S3 storage for encrypted blobs
4. Update tests

### Phase 5: Testing & Documentation (0.5 weeks)
1. Integration test suite (streaming + webhooks + KMS)
2. End-to-end flow validation
3. README updates
4. Deployment guide for v2.3

---

## Testing Strategy

### Streaming Tests
```python
async def test_streaming_returns_ndjson():
  async with AsyncClient(...) as client:
    async with client.stream("POST", "/crawl", json={"stream": True, ...}) as response:
      lines = []
      async for line in response.aiter_lines():
        lines.append(json.loads(line))
      assert lines[-1]["completed"] == True
```

### Webhook Tests
```python
async def test_webhook_delivery_on_completion():
  # Mock webhook receiver
  webhook_server = WebhookTestServer()
  
  response = await client.post("/crawl", json={
    "webhook_url": webhook_server.url,
    "webhook_secret": "test-secret"
  })
  
  # Wait for job completion
  await webhook_server.wait_for_delivery(timeout=30)
  
  # Verify signature
  assert verify_webhook_signature(
    webhook_server.last_payload,
    webhook_server.last_signature,
    "test-secret"
  )
```

### KMS Tests
```python
async def test_kms_decrypt_on_startup():
  settings = OrchestratorSettings(kms_backend="aws_kms", ...)
  app = create_app(settings)
  
  # KMS client initialized and tested
  assert isinstance(app.state.kms_client, KMSClient)
  assert await app.state.kms_client.is_healthy() == True
```

---

## Dependency Additions

### For Webhooks
- (None — use stdlib `hmac`, `requests` already available)

### For KMS
- `boto3>=1.26.0` (AWS KMS)
- `hvac>=1.1.0` (HashiCorp Vault)
- `azure-identity>=1.13.0` (Azure Key Vault)

### For bcrypt
- `bcrypt>=4.0.0`

---

## Documentation Updates

### README.md
- Add streaming example
- Add webhook configuration section
- Add KMS setup instructions (AWS, Vault, Azure)

### New Files
- `STREAMING_GUIDE.md` — Streaming API usage
- `WEBHOOK_GUIDE.md` — Webhook setup and testing
- `KMS_SETUP.md` — KMS configuration per backend

---

## Known Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Streaming ties up client connection | Add timeout (default 5 min), allow pause/resume |
| Webhook delivery failures cascade | DLQ + admin retry endpoint |
| KMS key rotation breaks decryption | Support key version in envelope, implement rotation logic |
| KMS latency adds to crawl time | Cache decrypted keys for 1 hour, use envelope encryption |
| Vault dependency adds operational cost | Optional — fallback to local key for dev, AWS KMS for prod |

---

## Success Criteria

- ✅ Streaming delivers 100+ pages with <100ms latency per page
- ✅ Webhooks deliver within 30s of job completion
- ✅ Webhook retries succeed after transient failures
- ✅ KMS integration reduces credential exposure (keys never in code)
- ✅ All v2.3 features integrated without breaking v2.2 API
- ✅ Test coverage >80% for new features
- ✅ Docker Compose stack builds and test suite passes

---

## Optional (Post-v2.3)

- Streaming pause/resume for long-running crawls
- Webhook delivery analytics dashboard
- KMS key rotation automation
- Service account webhook credentials
- Rate limiting on webhook deliveries

---

## Rollout Plan

### Beta (Week 1 of release)
- Deploy v2.3.0-beta to staging
- Internal testing: streaming, webhooks, KMS
- Gather feedback

### Release Candidate (Week 2)
- v2.3.0-rc1 with feedback incorporated
- Performance testing (streaming with 1000+ pages)
- Security review (webhook signatures, KMS access)

### GA (Week 3)
- v2.3.0 general availability
- Announce to users
- Provide migration guide from v2.2 (backward compatible)

---

## Success Metrics

- Streaming performance: <50ms TTFB, <100ms per page
- Webhook success rate: >99% with retry
- KMS latency: <200ms per encrypt/decrypt
- Test coverage: >85% for new code
- 0 production incidents in first 2 weeks

---

**Next Step:** Once v2.3 work begins, create a detailed implementation branch and tracking plan.

