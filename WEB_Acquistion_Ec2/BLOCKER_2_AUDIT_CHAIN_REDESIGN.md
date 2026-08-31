# Blocker 2: Audit Chain Redesign

**Effort:** 3-4 days  
**Complexity:** High (requires schema + logic changes)  
**Risk:** Medium (breaking change to audit storage format)  
**Priority:** CRITICAL (compliance blocker — GDPR audit trail requirement)

---

## Problem Statement

### Current Design Flaw

The audit logger stores **all events for a single crawl job** under a **single Redis key**: `audit:crawl:{job_id}`

**Example (4-page crawl):**
```
Page 1: audit:crawl:550e8400-e29b-41d4-a716-446655440000 = {entry_hash: hash1, prior_hash: ""}
Page 2: (overwrites) = {entry_hash: hash2, prior_hash: "hash1"}  ← hash1 lost!
Page 3: (overwrites) = {entry_hash: hash3, prior_hash: "hash2"}
Page 4: (overwrites) = {entry_hash: hash4, prior_hash: "hash3"}
```

**Result:** 
- Only the **last page's audit record is stored**; pages 1-3 are deleted
- Hash chain is broken: hash1 → hash2 → hash3 exists only in memory, not in Redis
- `verify_chain_integrity()` cannot reconstruct the chain because intermediate hashes are gone
- Audit trail for multi-page crawls is **NOT immutable** — data loss occurs

### Hash Chain Verification Broken

`verify_chain_integrity()` (audit_logger.py line 200+) tries to reconstruct the chain by:
1. Query all `audit:*` keys from Redis
2. Sort by key name alphabetically
3. Verify each entry's `prior_hash` matches previous entry's `entry_hash`

**Problem with UUID job IDs:**
```
Keys in Redis (alphabetical order):
  audit:crawl:550e8400-e29b-41d4-a716-446655440000
  audit:crawl:750a9b11-c40e-42f5-b826-557766551111
  audit:policy:550e8400-e29b-41d4-a716-446655440000
  audit:pii:550e8400-e29b-41d4-a716-446655440000

Alphabetical sort ≠ insertion order
So chain verification fails: prior_hash of key[1] ≠ entry_hash of key[0]
```

### Impact

| Requirement | Current | After Fix |
|-------------|---------|-----------|
| Immutable multi-page audit trail | ❌ BROKEN | ✅ Per-page records |
| HMAC chain integrity | ❌ IMPOSSIBLE | ✅ Verifiable chain |
| GDPR audit trail (6-month retention) | ❌ Not trustworthy | ✅ Cryptographic proof |
| Policy/PII decision auditability | ⚠️ Partial (overwrites) | ✅ Complete |
| Tamper detection | ❌ False positive risk | ✅ Reliable |

---

## Solution: Global Sequence Number

Instead of per-job keys, use a **single global sequence counter** for all audit entries.

### New Schema

**Redis keys:**
```
audit:entry:1                    # First audit record (any type)
audit:entry:2                    # Second audit record
audit:entry:3                    # ...
audit:sequence                   # Counter (current = 3)
audit:index:crawl:{job_id}       # [1, 2, 5] (which entry numbers belong to this job)
audit:index:job:{user_id}        # [1, 2, 5] (which entries are from this user)
```

**Entry format (same for all types):**
```json
{
  "sequence": 1,
  "timestamp": "2026-05-17T10:30:00Z",
  "event_type": "crawl_job" | "admin_action" | "policy_decision" | "pii_detection",
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "page_number": 1,  // For crawl_job events only
  "user_id": "operator",
  "username": "operator",
  "details": {...},
  "entry_hash": "abc123...",
  "prior_hash": "def456..."  // Hash of entry:0 (immutable start)
}
```

### Implementation

#### Step 1: Modify AuditLogger Constructor

```python
class AuditLogger:
    def __init__(self, redis_client: aioredis.Redis, hmac_secret: str, ...):
        self._redis = redis_client
        self._hmac_secret = hmac_secret.encode()
        self._sequence_counter_key = "audit:sequence"
        self._immutable_start_hash = ""  # Will be set on first entry
```

#### Step 2: Add Sequence Helper

```python
async def _get_next_sequence(self) -> int:
    """Get next sequence number and increment counter."""
    return await self._redis.incr(self._sequence_counter_key)

async def _get_prior_hash(self) -> str:
    """Get the prior hash (last entry's hash, or start hash for first entry)."""
    # Get last sequence number
    seq = await self._redis.get(self._sequence_counter_key)
    if not seq:
        return ""  # First entry ever
    
    seq_int = int(seq.decode() if isinstance(seq, bytes) else seq)
    if seq_int == 0:
        return ""  # First entry
    
    # Get previous entry's hash
    prev_entry = await self._redis.get(f"audit:entry:{seq_int}")
    if not prev_entry:
        return ""  # Shouldn't happen
    
    prev_obj = json.loads(prev_entry)
    return prev_obj.get("entry_hash", "")
```

#### Step 3: Refactor log_crawl_job()

```python
async def log_crawl_job(
    self,
    job_id: str,
    user_id: str,
    username: str,
    target_url: str,
    config_hash: str,
    extracted_schema: Optional[Dict] = None,
    data_volume_bytes: int = 0,
    pii_detection_count: int = 0,
    policy_decisions: Optional[Dict] = None,
    exit_status: str = "pending",
    page_number: int = 1,  # NEW: track page
) -> tuple[int, str]:  # Return (sequence, entry_hash)
    """Log a crawl job page with sequence-based chaining."""
    timestamp = datetime.now(timezone.utc).isoformat()
    
    # Get global sequence number
    sequence = await self._get_next_sequence()
    prior_hash = await self._get_prior_hash()
    
    entry = {
        "sequence": sequence,
        "timestamp": timestamp,
        "event_type": "crawl_job",
        "job_id": job_id,
        "page_number": page_number,
        "user_id": user_id,
        "username": username,
        "target_url": target_url,
        "config_hash": config_hash,
        "extracted_schema": extracted_schema,
        "data_volume_bytes": data_volume_bytes,
        "pii_detection_count": pii_detection_count,
        "policy_decisions": policy_decisions or {},
        "exit_status": exit_status,
    }
    
    # Compute hash with prior hash
    entry_hash = self._compute_entry_hash(entry, prior_hash)
    entry["entry_hash"] = entry_hash
    entry["prior_hash"] = prior_hash
    
    # Store entry
    ttl_seconds = self._retention_days * 86400
    await self._redis.set(
        f"audit:entry:{sequence}",
        json.dumps(entry),
        ex=ttl_seconds,
    )
    
    # Add to job index (for querying by job_id)
    await self._redis.lpush(
        f"audit:index:job:{job_id}",
        sequence,
        ex=ttl_seconds,
    )
    
    # Add to user index (for querying by user)
    await self._redis.lpush(
        f"audit:index:user:{user_id}",
        sequence,
        ex=ttl_seconds,
    )
    
    if self._siem_endpoint:
        await self._send_to_siem(entry)
    
    logger.info(f"Audit entry {sequence}: crawl {job_id} page {page_number} by {username}")
    return sequence, entry_hash
```

#### Step 4: Refactor Other Log Methods

Apply the same pattern to:
- `log_policy_decision()` — use sequence, add to index
- `log_pii_detection()` — use sequence, add to index
- `log_user_action()` — use sequence, add to index

Each gets:
```python
sequence = await self._get_next_sequence()
prior_hash = await self._get_prior_hash()
# ... build entry ...
# Store at audit:entry:{sequence}
# Add to audit:index:job:{job_id} and audit:index:user:{user_id}
```

#### Step 5: Rebuild verify_chain_integrity()

```python
async def verify_chain_integrity(self) -> bool:
    """Verify HMAC chain integrity using global sequence."""
    try:
        # Get current sequence number
        current_seq = await self._redis.get("audit:sequence")
        if not current_seq:
            # No entries yet
            return True
        
        current_seq = int(current_seq.decode() if isinstance(current_seq, bytes) else current_seq)
        
        # Verify chain from entry:1 to current
        prior_hash = ""
        for seq in range(1, current_seq + 1):
            entry_data = await self._redis.get(f"audit:entry:{seq}")
            if not entry_data:
                logger.error(f"Missing audit entry {seq}")
                return False
            
            entry = json.loads(entry_data)
            
            # Verify prior_hash matches expected
            if entry.get("prior_hash") != prior_hash:
                logger.error(
                    f"Chain broken at entry {seq}: "
                    f"expected prior_hash={prior_hash}, got {entry.get('prior_hash')}"
                )
                return False
            
            # Verify entry hash
            computed_hash = self._compute_entry_hash(entry, prior_hash)
            if computed_hash != entry.get("entry_hash"):
                logger.error(f"Hash mismatch at entry {seq}")
                return False
            
            # Move to next
            prior_hash = entry.get("entry_hash")
        
        logger.info(f"Audit chain verified: {current_seq} entries, all hashes correct")
        return True
    
    except Exception as e:
        logger.error(f"Chain verification error: {e}")
        return False
```

#### Step 6: Add Query Methods

```python
async def get_job_audit_trail(self, job_id: str, limit: int = 100) -> list[Dict]:
    """Get all audit entries for a specific job."""
    # Query audit:index:job:{job_id} to get sequence numbers
    sequences = await self._redis.lrange(f"audit:index:job:{job_id}", 0, limit - 1)
    
    entries = []
    for seq_bytes in sequences:
        seq = int(seq_bytes.decode() if isinstance(seq_bytes, bytes) else seq_bytes)
        entry_data = await self._redis.get(f"audit:entry:{seq}")
        if entry_data:
            entries.append(json.loads(entry_data))
    
    return sorted(entries, key=lambda x: x["sequence"])

async def get_user_audit_trail(self, user_id: str, limit: int = 100) -> list[Dict]:
    """Get all audit entries for a specific user."""
    sequences = await self._redis.lrange(f"audit:index:user:{user_id}", 0, limit - 1)
    
    entries = []
    for seq_bytes in sequences:
        seq = int(seq_bytes.decode() if isinstance(seq_bytes, bytes) else seq_bytes)
        entry_data = await self._redis.get(f"audit:entry:{seq}")
        if entry_data:
            entries.append(json.loads(entry_data))
    
    return sorted(entries, key=lambda x: x["sequence"])

async def get_audit_entries(self, offset: int = 0, limit: int = 100) -> list[Dict]:
    """Get paginated audit entries (used by /api/v1/audit/logs)."""
    current_seq = await self._redis.get("audit:sequence")
    if not current_seq:
        return []
    
    current_seq = int(current_seq.decode() if isinstance(current_seq, bytes) else current_seq)
    
    # Paginate from current_seq down
    start = max(1, current_seq - offset)
    end = max(1, start - limit + 1)
    
    entries = []
    for seq in range(start, end - 1, -1):
        entry_data = await self._redis.get(f"audit:entry:{seq}")
        if entry_data:
            entries.append(json.loads(entry_data))
    
    return entries
```

---

## Integration Changes

### 1. Update crawl.py to Pass page_number

```python
# In _run_crawl() loop, track page count
page_number = 1
for url in frontier:
    # ... crawl logic ...
    
    # Log with page number
    await ctx.audit_logger.log_crawl_job(
        job_id=job_id,
        user_id=user_id,
        username=username,
        target_url=url,
        config_hash=manifest_hash,
        pii_detection_count=sum(pii_counts.values()),
        exit_status="page_completed",
        page_number=page_number,  # NEW
    )
    page_number += 1
```

### 2. Update audit_router.py to Use New Query Methods

```python
@router.get("/logs")
async def get_audit_logs(
    request: Request,
    limit: int = 100,
    offset: int = 0,
    current_user: tuple = Depends(require_permission(Permission.AUDIT_READ)),
):
    """Get paginated audit entries."""
    ctx = request.app.state
    
    # New method instead of scanning Redis keys
    entries = await ctx.audit_logger.get_audit_entries(offset=offset, limit=limit)
    
    return {
        "records": entries,
        "total": len(entries),
        "offset": offset,
        "limit": limit,
    }

@router.get("/verify")
async def verify_audit_chain(
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.AUDIT_READ)),
):
    """Verify chain integrity."""
    ctx = request.app.state
    integrity_ok = await ctx.audit_logger.verify_chain_integrity()
    
    return {
        "integrity": integrity_ok,
        "checked_at": datetime.utcnow().isoformat(),
    }
```

---

## Testing

### Unit Tests

```python
@pytest.mark.asyncio
async def test_sequence_based_chaining():
    """Multiple audit entries have correct sequence and chain."""
    logger = AuditLogger(mock_redis, "secret")
    
    # Log 3 entries
    seq1, hash1 = await logger.log_crawl_job(..., page_number=1)
    seq2, hash2 = await logger.log_crawl_job(..., page_number=2)
    seq3, hash3 = await logger.log_crawl_job(..., page_number=3)
    
    # Verify sequences
    assert seq1 == 1
    assert seq2 == 2
    assert seq3 == 3
    
    # Verify chain
    entry1 = json.loads(await mock_redis.get("audit:entry:1"))
    entry2 = json.loads(await mock_redis.get("audit:entry:2"))
    entry3 = json.loads(await mock_redis.get("audit:entry:3"))
    
    assert entry1["prior_hash"] == ""
    assert entry2["prior_hash"] == entry1["entry_hash"]
    assert entry3["prior_hash"] == entry2["entry_hash"]

@pytest.mark.asyncio
async def test_chain_integrity_verified():
    """verify_chain_integrity() returns True for valid chain."""
    logger = AuditLogger(mock_redis, "secret")
    
    await logger.log_crawl_job(..., page_number=1)
    await logger.log_crawl_job(..., page_number=2)
    
    integrity = await logger.verify_chain_integrity()
    assert integrity is True

@pytest.mark.asyncio
async def test_chain_integrity_detects_tampering():
    """verify_chain_integrity() detects hash changes."""
    logger = AuditLogger(mock_redis, "secret")
    
    await logger.log_crawl_job(..., page_number=1)
    
    # Tamper with entry
    entry = json.loads(await mock_redis.get("audit:entry:1"))
    entry["target_url"] = "CHANGED"
    await mock_redis.set("audit:entry:1", json.dumps(entry))
    
    integrity = await logger.verify_chain_integrity()
    assert integrity is False

@pytest.mark.asyncio
async def test_job_audit_trail_query():
    """Can query all entries for a specific job."""
    logger = AuditLogger(mock_redis, "secret")
    
    job_id = "550e8400"
    await logger.log_crawl_job(job_id=job_id, ..., page_number=1)
    await logger.log_crawl_job(job_id=job_id, ..., page_number=2)
    await logger.log_crawl_job(job_id=job_id, ..., page_number=3)
    
    trail = await logger.get_job_audit_trail(job_id)
    assert len(trail) == 3
    assert all(e["job_id"] == job_id for e in trail)
```

### Integration Test

```python
@pytest.mark.asyncio
async def test_multi_page_crawl_audit_complete():
    """All pages of a crawl are audited (not overwritten)."""
    # Start crawl with 3 pages
    job_id = "test-job"
    
    # Crawl 3 pages
    for page in range(1, 4):
        await audit_logger.log_crawl_job(
            job_id=job_id,
            ...,
            page_number=page,
        )
    
    # Query job trail
    trail = await audit_logger.get_job_audit_trail(job_id)
    assert len(trail) == 3
    assert trail[0]["page_number"] == 1
    assert trail[1]["page_number"] == 2
    assert trail[2]["page_number"] == 3
    
    # Verify chain is intact
    assert await audit_logger.verify_chain_integrity() is True
```

---

## Migration Strategy

### For Existing Data

1. **Option A: Fresh Deployment**
   - Deploy new code
   - Discard old audit entries (90-day retention expires naturally)
   - New entries use sequence scheme
   - Takes ~3 months for full transition

2. **Option B: Migration Job**
   - Write script to:
     1. Read all old `audit:crawl:*`, `audit:admin:*`, `audit:policy:*` entries
     2. Assign sequence numbers in insertion order (estimate from timestamp)
     3. Recompute HMAC chain with new schema
     4. Write to new `audit:entry:*` keys
   - Effort: ~1-2 days for migration script + testing
   - Risk: Need to verify old timestamps are monotonic

### Recommended: Option A (Simpler)
- Deploy v2.2.1 with new schema
- Tag old entries as "v2.1 audit (deprecated)"
- Let old entries expire naturally
- All new audit trails use sequence scheme

---

## Files to Modify

| File | Changes |
|------|---------|
| `orchestrator/enterprise/audit_logger.py` | Complete rewrite of log_*() methods, add sequence logic, new query methods |
| `orchestrator/routers/crawl.py` | Pass `page_number` to audit_logger calls |
| `orchestrator/routers/audit_router.py` | Use new query methods instead of Redis key scan |
| `tests/enterprise/test_security.py` | Update tests for new schema |
| `tests/integration/test_audit_trail.py` | Add sequence/chain verification tests |

**Total LOC:** ~400 (audit_logger rewrite) + ~100 (integration changes) + ~150 (tests)

---

## Success Criteria

✅ Each page of a multi-page crawl gets its own audit entry  
✅ Entries are chained via HMAC (prior_hash → entry_hash)  
✅ `verify_chain_integrity()` detects any tampering or missing entries  
✅ Can query all entries for a specific job_id  
✅ Can query all entries for a specific user_id  
✅ `/api/v1/audit/logs` returns paginated entries in correct order  
✅ All tests pass (unit + integration)  
✅ No breaking changes to `/api/v1/audit/*` endpoint signatures  

---

## Timeline

| Phase | Effort | Blockers |
|-------|--------|----------|
| Rewrite AuditLogger | 1.5 days | None |
| Integration (crawl.py, audit_router.py) | 0.5 days | AuditLogger done |
| Testing (unit + integration) | 1 day | Integration done |
| Review + fixes | 1 day | All tests passing |

**Total:** 3-4 days
