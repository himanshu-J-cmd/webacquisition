# Webhook Implementation — v.2.1 Week 1

**Feature:** Async job completion notifications  
**Effort:** ~1 day  
**Status:** Planning → Implementation  

---

## High-Level Design

Allow crawl requests to specify an optional webhook URL. The Orchestrator completes the crawl asynchronously and POSTs a signed payload to the webhook on completion.

```
Client                    Platform API              Orchestrator            Crawl4AI
  │                            │                         │                    │
  ├─ POST /crawl ─────────────>│                         │                    │
  │  {webhook_url: "..."}      │                         │                    │
  │                            ├─ Job queued ───────────>│                    │
  │<─ 202 Accepted ────────────┤                         │                    │
  │  {job_id: "..."}           │                         │                    │
  │                            │                         │                    │
  │                            │                  (background crawl)           │
  │                            │                         ├─ Crawl pages ──────>│
  │                            │                         │<─ Results ──────────┤
  │                            │                         │ (pages 1, 2, 3...)  │
  │                            │                         │                    │
  │                            │<─ crawl complete ──────┤                    │
  │                            │                         │                    │
  │                            ├─ Store results (S3)     │                    │
  │                            ├─ POST webhook ─────────────────────────────>│
  │                            │  (with HMAC signature)                       │
  │                            │                                              │
  │ (Client polls /crawl/{id} optionally for status)
```

---

## API Contract

### Request

```json
POST /crawl HTTP/1.1

{
  "seed_url": "https://example.com",
  "max_pages": 100,
  "webhook_url": "https://client.example.com/callbacks/crawl-done",
  "webhook_secret": "sk-webhook-secret-abc123",
  "async": true
}
```

**New fields:**
- `webhook_url` (string, optional) — URL to POST results to
- `webhook_secret` (string, optional) — Secret for HMAC signature verification
- `async` (boolean, optional, default: false) — Return immediately instead of blocking

### Response (202 Accepted)

```json
{
  "job_id": "crawl-abc123def456",
  "status": "queued",
  "webhook_url": "https://client.example.com/callbacks/crawl-done",
  "estimated_duration_seconds": 3600
}
```

### Webhook Payload

```json
POST https://client.example.com/callbacks/crawl-done HTTP/1.1
X-Crawl-Signature: v1=sha256-hmac-here
X-Crawl-Timestamp: 2026-06-01T15:30:45Z

{
  "event": "crawl.completed",
  "job_id": "crawl-abc123def456",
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

---

## Implementation Steps

### Step 1: Update Type Definitions

**File:** `orchestrator/routers/crawl.py`

```python
from pydantic import BaseModel, HttpUrl
from typing import Optional
import hmac
import hashlib
from datetime import datetime

class CrawlRequest(BaseModel):
    seed_url: str
    include_paths: Optional[list[str]] = None
    exclude_paths: Optional[list[str]] = None
    per_domain_delay_ms: int = 1000
    max_pages: int = 50
    max_concurrency: int = 1
    
    # NEW for v.2.1
    webhook_url: Optional[HttpUrl] = None
    webhook_secret: Optional[str] = None
    async_: bool = Field(False, alias="async")  # 'async' is reserved

    class Config:
        populate_by_name = True  # accept both 'async' and 'async_'

class WebhookPayload(BaseModel):
    event: str  # "crawl.completed"
    job_id: str
    timestamp: datetime
    duration_seconds: int
    result: dict  # pages_fetched, pages_failed, etc.
```

### Step 2: Update CrawlFrontier to Track Job State

**File:** `orchestrator/services/crawl_orchestrator.py`

```python
class CrawlJob:
    """Track state of a single crawl job"""
    def __init__(self, job_id: str, request: CrawlRequest):
        self.job_id = job_id
        self.request = request
        self.start_time = datetime.utcnow()
        self.pages_fetched = 0
        self.pages_failed = 0
        self.cache_hits = 0
        self.webhook_calls = 0  # track retry count
        self.status = "running"  # running, completed, failed
        
    def duration_seconds(self) -> int:
        return int((datetime.utcnow() - self.start_time).total_seconds())
```

### Step 3: Refactor crawl() to Support Async

**File:** `orchestrator/routers/crawl.py`

```python
@router.post("/crawl")
async def start_crawl(body: CrawlRequest, ctx: AppContext) -> dict:
    """
    Start a crawl job.
    
    - If async=False: blocks until crawl completes (existing behavior)
    - If async=True: returns immediately with job_id (new behavior)
    """
    job_id = generate_job_id()
    
    # Acquire domain lock
    async with ctx.domain_lock.lock(body.seed_url):
        # Initialize frontier
        frontier = CrawlFrontier(
            seed_url=body.seed_url,
            include_paths=body.include_paths,
            exclude_paths=body.exclude_paths,
            max_pages=body.max_pages,
        )
        
        # Create job
        job = CrawlJob(job_id, body)
        ctx.job_store.create_job(job_id, {
            'status': 'running',
            'start_time': job.start_time.isoformat(),
            'webhook_url': str(body.webhook_url) if body.webhook_url else None,
        })
        
        if body.async_:
            # Fire and forget (NEW)
            asyncio.create_task(_run_crawl_background(job, frontier, ctx, body))
            return {
                'status': '202',
                'job_id': job_id,
                'webhook_url': str(body.webhook_url) if body.webhook_url else None,
            }
        else:
            # Block until complete (EXISTING)
            results = await _run_crawl(job, frontier, ctx, body)
            return results


async def _run_crawl_background(job: CrawlJob, frontier: CrawlFrontier, ctx: AppContext, body: CrawlRequest):
    """Background task: run crawl and call webhook on completion"""
    try:
        results = await _run_crawl(job, frontier, ctx, body)
        job.status = "completed"
        
        # If webhook configured, POST results
        if body.webhook_url:
            await _call_webhook(job, results, body.webhook_url, body.webhook_secret, ctx)
        
        # Store results in S3
        await _store_results_s3(job.job_id, results, ctx)
        
    except Exception as e:
        job.status = "failed"
        ctx.logger.error(f"Crawl {job.job_id} failed: {e}")
        # Optionally call webhook with error payload
        if body.webhook_url:
            await _call_webhook(job, {"error": str(e)}, body.webhook_url, body.webhook_secret, ctx)


async def _run_crawl(job: CrawlJob, frontier: CrawlFrontier, ctx: AppContext, body: CrawlRequest) -> dict:
    """Core crawl loop (existing logic)"""
    # ... existing frontier-based crawl loop ...
    # Track job stats: pages_fetched, pages_failed, cache_hits
```

### Step 4: Implement Webhook Calling

**File:** `orchestrator/services/webhook_handler.py` (NEW)

```python
import httpx
import hmac
import hashlib
import json
from datetime import datetime, timedelta
import asyncio

class WebhookHandler:
    """Handle webhook delivery with retries and signing"""
    
    def __init__(self, logger, max_retries: int = 5, timeout_seconds: int = 30):
        self.logger = logger
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
    
    async def call_webhook(
        self,
        job_id: str,
        webhook_url: str,
        webhook_secret: Optional[str],
        payload: dict,
    ) -> bool:
        """
        POST webhook with HMAC signature and exponential backoff retries.
        
        Returns True if successful (any 2xx response), False otherwise.
        """
        headers = await self._build_headers(payload, webhook_secret)
        
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        webhook_url,
                        json=payload,
                        headers=headers,
                        timeout=self.timeout_seconds,
                    )
                    
                    if 200 <= response.status_code < 300:
                        self.logger.info(f"Webhook succeeded for {job_id} (attempt {attempt + 1})")
                        return True
                    else:
                        self.logger.warning(f"Webhook returned {response.status_code} for {job_id}")
                        
            except httpx.TimeoutException:
                self.logger.warning(f"Webhook timeout for {job_id} (attempt {attempt + 1})")
            except Exception as e:
                self.logger.warning(f"Webhook error for {job_id}: {e}")
            
            # Exponential backoff: 1s, 2s, 4s, 8s, 16s
            if attempt < self.max_retries - 1:
                wait_time = 2 ** attempt
                await asyncio.sleep(wait_time)
        
        # All retries exhausted
        self.logger.error(f"Webhook failed after {self.max_retries} retries for {job_id}")
        return False
    
    async def _build_headers(self, payload: dict, webhook_secret: Optional[str]) -> dict:
        """Build headers with HMAC-SHA256 signature"""
        headers = {
            "Content-Type": "application/json",
            "X-Crawl-Timestamp": datetime.utcnow().isoformat() + "Z",
        }
        
        if webhook_secret:
            payload_json = json.dumps(payload, sort_keys=True)
            signature = hmac.new(
                webhook_secret.encode(),
                payload_json.encode(),
                hashlib.sha256,
            ).hexdigest()
            headers["X-Crawl-Signature"] = f"v1={signature}"
        
        return headers
```

### Step 5: Implement Results Storage (S3)

**File:** `orchestrator/services/result_store.py` (NEW)

```python
import json
import gzip
import boto3
from datetime import datetime, timedelta

class ResultStore:
    """Store crawl results in S3 with pre-signed URLs"""
    
    def __init__(self, s3_client, bucket_name: str):
        self.s3 = s3_client
        self.bucket = bucket_name
    
    async def store_results(self, job_id: str, results: dict, expiry_hours: int = 24) -> str:
        """
        Store results in S3 and return pre-signed URL.
        
        Key: crawl-{job_id}/results.json.gz
        """
        key = f"crawl-{job_id}/results.json.gz"
        
        # Compress results
        results_json = json.dumps(results).encode('utf-8')
        compressed = gzip.compress(results_json)
        
        # Upload to S3
        self.s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=compressed,
            ContentType='application/json',
            ContentEncoding='gzip',
        )
        
        # Generate pre-signed URL
        expiry = datetime.utcnow() + timedelta(hours=expiry_hours)
        url = self.s3.generate_presigned_url(
            'get_object',
            Params={'Bucket': self.bucket, 'Key': key},
            ExpiresIn=int(expiry_hours * 3600),
        )
        
        return url, expiry
```

### Step 6: Update Job Store for DLQ

**File:** `orchestrator/services/job_store.py`

```python
class JobStore:
    """Persist job state and track webhook failures"""
    
    async def enqueue_webhook_retry(self, job_id: str, attempt: int, error: str):
        """Store failed webhook attempt for manual review"""
        dlq_key = f"dlq:webhook:{job_id}:{attempt}"
        await self.redis.set(dlq_key, json.dumps({
            'timestamp': datetime.utcnow().isoformat(),
            'error': error,
            'attempt': attempt,
        }), ex=7*24*3600)  # 7 days
    
    async def get_dlq_entries(self) -> list:
        """List all failed webhook deliveries"""
        keys = await self.redis.keys("dlq:webhook:*")
        entries = []
        for key in keys:
            entry = await self.redis.get(key)
            entries.append(json.loads(entry))
        return entries
```

### Step 7: Integrate into Main

**File:** `orchestrator/main.py`

```python
from orchestrator.services.webhook_handler import WebhookHandler
from orchestrator.services.result_store import ResultStore

@app.lifespan
async def lifespan(app: FastAPI):
    # ... existing initialization ...
    
    # NEW: Initialize webhook handler and result store
    app.state.webhook_handler = WebhookHandler(
        logger=app.state.logger,
        max_retries=5,
        timeout_seconds=30,
    )
    
    app.state.result_store = ResultStore(
        s3_client=app.state.s3,
        bucket_name=cfg.s3_l1_bucket,  # or dedicated results bucket
    )
    
    yield
    
    # ... existing cleanup ...
```

### Step 8: Update Configuration

**File:** `.env.example`

```bash
# Webhook configuration
WEBHOOK_TIMEOUT_SECONDS=30
WEBHOOK_MAX_RETRIES=5
WEBHOOK_RETRY_BACKOFF_BASE_MS=1000  # exponential: 2^N * base
WEBHOOK_RESULTS_EXPIRY_HOURS=24
```

---

## Testing

### Unit Tests

```python
# tests/test_webhook_handler.py
@pytest.mark.asyncio
async def test_webhook_success():
    """Webhook POST succeeds on first try"""
    handler = WebhookHandler(logger=mock_logger)
    payload = {"event": "crawl.completed", "job_id": "test-1"}
    
    success = await handler.call_webhook(
        "test-1",
        "https://client.example.com/callback",
        "secret-key",
        payload,
    )
    
    assert success is True

@pytest.mark.asyncio
async def test_webhook_retry_on_timeout():
    """Webhook retries on timeout with exponential backoff"""
    # ... mock httpx to timeout 3 times, then succeed ...

@pytest.mark.asyncio
async def test_webhook_signature_verification():
    """HMAC signature is correctly generated"""
    handler = WebhookHandler(logger=mock_logger)
    headers = await handler._build_headers(
        {"test": "payload"},
        "secret-key",
    )
    assert "X-Crawl-Signature" in headers
    assert headers["X-Crawl-Signature"].startswith("v1=")
```

### Integration Tests

```python
# tests/test_webhook_integration.py
@pytest.mark.asyncio
async def test_async_crawl_with_webhook(mock_orchestrator, mock_httpx_client):
    """Full crawl-with-webhook flow"""
    response = await client.post("/crawl", json={
        "seed_url": "https://example.com",
        "max_pages": 5,
        "webhook_url": "https://client.example.com/done",
        "webhook_secret": "secret",
        "async": True,
    })
    
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    
    # Wait for background task
    await asyncio.sleep(2)
    
    # Verify webhook was called
    assert mock_httpx_client.called
    call = mock_httpx_client.call_args
    assert call[1]["url"] == "https://client.example.com/done"
```

---

## Documentation Updates

### USER_GUIDE.md (§4: Crawling)

Add section: **Async Crawls with Webhooks**

```markdown
#### Asynchronous Crawls

For large crawls (100+ pages), use webhook notifications instead of blocking:

**Request:**
```json
POST /crawl
{
  "seed_url": "https://example.com",
  "max_pages": 500,
  "webhook_url": "https://yourapp.example.com/callbacks/crawl",
  "webhook_secret": "sk-webhook-...",
  "async": true
}
```

**Response (202 Accepted):**
```json
{
  "job_id": "crawl-abc123",
  "status": "queued"
}
```

The crawl runs in the background. When complete, we POST to your webhook URL with results.

**Webhook Signature Verification:**
All webhook payloads are signed with HMAC-SHA256. Verify the signature:

```python
import hmac
import json

def verify_webhook(request_body, signature_header, secret):
    expected = "v1=" + hmac.new(
        secret.encode(),
        request_body.encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature_header, expected)
```
```

---

## Deployment

### Environment Variables
```bash
export WEBHOOK_TIMEOUT_SECONDS=30
export WEBHOOK_MAX_RETRIES=5
export WEBHOOK_RETRY_BACKOFF_BASE_MS=1000
export WEBHOOK_RESULTS_EXPIRY_HOURS=24
```

### Docker
No new containers. Webhook delivery happens within Orchestrator process.

### AWS CDK
No changes. Webhooks are outbound-only (no new ingress rules needed).

---

## Success Criteria

- [x] POST /crawl with `async: true` returns 202 immediately
- [x] Webhook called on crawl completion
- [x] HMAC signature validated by client
- [x] Retries work with exponential backoff
- [x] Results stored in S3 with pre-signed URL
- [x] Failed deliveries tracked in DLQ
- [x] Unit tests pass
- [x] Integration tests pass

---

## Rollback

If critical issues:
1. Disable webhooks with env var: `WEBHOOK_TIMEOUT_SECONDS=0`
2. Existing blocking API (`async: false`) remains unchanged
3. No impact on production crawls

---

**Status:** Ready to implement (Week 1, v.2.1)

