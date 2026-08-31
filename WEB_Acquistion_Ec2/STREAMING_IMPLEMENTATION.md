# v.2.1 Streaming API Implementation Guide

## Overview

The v.2.1 Streaming API enables real-time delivery of crawl results as they complete, instead of waiting for the entire crawl to finish. Results are streamed as **NDJSON** (newline-delimited JSON), making them suitable for:

- Real-time progress monitoring in web clients
- Processing large crawls without buffering all results in memory
- Immediate error handling and retry logic per-page
- Integration with event-driven architectures

## Architecture

### Streaming Request Flow

```
Client sends POST /api/crawl
  ↓
CrawlRequestV21(stream=true, ...)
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

### Streaming Response Format

Each line is valid JSON and terminates with `\n`:

**Page Result Line:**
```json
{"page": 1, "url": "https://example.com", "status": "ok", "cached": false, "formats": {"markdown": "# Page\n...", "html": "<html>..."}}
```

**Error Result Line:**
```json
{"page": 2, "url": "https://example.com/error", "status": "error", "error": "Connection timeout after 30s"}
```

**Summary Line (final):**
```json
{"completed": true, "job_id": "crawl-abc123", "pages_fetched": 5, "pages_failed": 1, "duration_seconds": 42, "timestamp": "2026-05-15T10:30:00Z"}
```

## Implementation Details

### Request Definition

**Endpoint:** `POST /api/crawl`

**Headers:**
```
Content-Type: application/json
```

**Body:**
```json
{
  "seed_url": "https://example.com",
  "include_paths": ["/blog/**", "/docs/**"],
  "exclude_paths": ["/api/**", "/_internal/**"],
  "per_domain_delay_ms": 1000,
  "max_pages": 50,
  "max_concurrency": 1,
  "stream": true
}
```

**Response:**
```
HTTP/1.1 200 OK
Content-Type: application/x-ndjson
Transfer-Encoding: chunked

{"page": 1, "url": "...", ...}
{"page": 2, "url": "...", ...}
...
{"completed": true, ...}
```

### Core Implementation

**File:** `orchestrator/routers/crawl_v21.py`

```python
@router.post("/api/crawl")
async def start_crawl(body: CrawlRequestV21, ctx):
    # ... validation and setup ...

    if body.stream:
        async def stream_results():
            try:
                async for line in _run_crawl_streaming(job_id, body, frontier, ctx):
                    yield line
            except Exception as e:
                ctx.logger.error(f"Streaming error for {job_id}: {e}")
                yield f'{{"error": "{str(e)}"}}\n'

        return StreamingResponse(
            stream_results(),
            media_type="application/x-ndjson",
        )
```

**Streaming Generator:** `orchestrator/services/stream_handler.py`

```python
async def _run_crawl_streaming(job_id, body, frontier, ctx):
    page_count = 0
    pages_failed = 0
    start_time = datetime.utcnow()

    try:
        while not frontier.is_complete():
            url = frontier.pop_next()
            if not url:
                await asyncio.sleep(0.1)
                continue

            page_count += 1

            # Check L1 cache
            cached = ctx.cache.get_l1(url)
            if cached:
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "ok",
                    "cached": True,
                    "formats": cached.get("formats", {}),
                })
                frontier.discover_and_enqueue(url, cached.get("html", ""))
                continue

            # Fetch from Crawl4AI
            try:
                result = await ctx.crawl4ai.scrape(body)
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "ok",
                    "cached": False,
                    "formats": result.get("formats", {}),
                })
                frontier.discover_and_enqueue(url, result.get("html", ""))

            except Exception as e:
                pages_failed += 1
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "error",
                    "error": str(e),
                })

            await asyncio.sleep(body.per_domain_delay_ms / 1000)

    finally:
        duration = (datetime.utcnow() - start_time).total_seconds()
        yield json_line({
            "completed": True,
            "job_id": job_id,
            "pages_fetched": page_count - pages_failed,
            "pages_failed": pages_failed,
            "duration_seconds": int(duration),
            "timestamp": datetime.utcnow().isoformat() + "Z",
        })
        ctx.job_store.update_job(job_id, {...})
```

## Client Implementation

### JavaScript Streaming Client

**Example: Parse streaming response in browser**

```javascript
async function crawlStream() {
    const response = await fetch('/api/crawl', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            seed_url: 'https://example.com',
            stream: true,
            max_pages: 50,
        }),
    });

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop(); // Keep incomplete line

        for (const line of lines) {
            if (!line.trim()) continue;

            const result = JSON.parse(line);

            if (result.completed) {
                console.log('Crawl completed:', {
                    pages_fetched: result.pages_fetched,
                    pages_failed: result.pages_failed,
                    duration: result.duration_seconds,
                });
                break;
            }

            console.log(`[${result.page}] ${result.url}`, {
                status: result.status,
                cached: result.cached,
            });
        }
    }
}
```

### Python Streaming Client

**Example: Process stream in Python**

```python
import requests
import json

def crawl_stream(seed_url, max_pages=50):
    response = requests.post(
        'http://localhost:8000/api/crawl',
        json={
            'seed_url': seed_url,
            'stream': True,
            'max_pages': max_pages,
        },
        stream=True,
    )

    response.raise_for_status()

    for line in response.iter_lines():
        if not line:
            continue

        result = json.loads(line)

        if result.get('completed'):
            print(f"Crawl completed: {result['pages_fetched']} pages, "
                  f"{result['pages_failed']} failed, "
                  f"{result['duration_seconds']}s")
            break

        print(f"[{result['page']}] {result['url']} "
              f"({result['status']}, cached={result.get('cached', False)})")
        
        if result['status'] == 'error':
            print(f"  Error: {result['error']}")

# Usage
crawl_stream('https://example.com')
```

## Performance Characteristics

### Memory Usage

- **Streaming:** O(1) memory per page (yield immediately)
- **Blocking:** O(n) memory for all pages (collect in list)
- **Benefit:** Large crawls don't exhaust memory

### Latency

- **First page:** ~2-3 seconds (Crawl4AI + processing)
- **Subsequent pages:** 1s (per_domain_delay_ms) + processing
- **Benefit:** Client sees results immediately

### Network

- **Chunked transfer encoding:** Reduces latency
- **No buffering:** Streaming header sent immediately
- **Typical throughput:** 10-100 pages/second depending on page complexity

## Error Handling

### Per-Page Error Recovery

Each page error is isolated—failure doesn't stop the crawl:

```json
{"page": 5, "url": "https://example.com/fail", "status": "error", "error": "Connection timeout"}
```

Client can:
- Log and continue
- Trigger alerts for specific error types
- Implement per-URL retry logic

### Stream Interruption

If the connection closes unexpectedly:
- Client receives partial results up to that point
- Summary line is NOT sent (client detects incomplete)
- Client should retry entire crawl or specific failed URLs

### Handling Large Pages

Crawl4AI provides streaming content in chunks:
- HTML parsing happens before yield
- Formats (markdown, html, etc.) are complete
- Large pages don't block subsequent URLs

## Testing

**Unit Tests:** `tests/test_v21_integration.py::TestStreamingCrawlResults`

```bash
pytest tests/test_v21_integration.py::TestStreamingCrawlResults -v
```

**Integration Test:**

```bash
# Start server
docker-compose up

# Stream crawl in terminal
curl -N \
  -H "Content-Type: application/json" \
  -d '{"seed_url":"https://example.com","stream":true,"max_pages":10}' \
  http://localhost:8000/api/crawl | \
  jq -s '[.[] | select(.page)] | length'
```

## Deployment Considerations

### Load Balancer Configuration

Enable streaming responses:

```nginx
location /api/crawl {
    proxy_buffering off;
    proxy_request_buffering off;
    proxy_http_version 1.1;
    proxy_pass http://orchestrator:8000;
}
```

### Scalability

- **Single orchestrator:** ~50 concurrent streams (limited by Crawl4AI browser pool)
- **Multiple orchestrators:** Load balance with sticky sessions (same client → same orchestrator)
- **Crawl4AI scaling:** Increase MAX_CONCURRENT_TASKS, browser pool size

### Monitoring

- Monitor active streaming connections: `netstat -an | grep ESTABLISHED | wc -l`
- Watch for incomplete responses: `error_responses_without_summary` metric
- Track streaming duration distribution

## Comparison: Streaming vs. Blocking vs. Async

| Feature | Streaming | Blocking | Async (Webhook) |
|---------|-----------|----------|-----------------|
| Response time | Immediate | After crawl | Immediate (202) |
| Client sees results | As they arrive | At the end | Later (via webhook) |
| Memory usage | O(1) | O(n) | O(1) |
| Good for | Large crawls, live dashboards | Small crawls, batch jobs | Background jobs, webhooks |
| Implementation | `stream=true` | (default) | `async_mode=true` |

## Troubleshooting

**Issue:** Client receives only partial response

- Check network timeout settings (firewall, load balancer)
- Verify `proxy_buffering off` in nginx config
- Check orchestrator logs for streaming errors

**Issue:** Very high latency on first page

- Check Crawl4AI health: `curl http://crawl4ai:11235/health`
- Review Crawl4AI logs for resource constraints
- Monitor browser pool utilization

**Issue:** Pages come in slower than expected

- Increase `max_concurrency` if available
- Reduce `per_domain_delay_ms` if rate-limiting isn't required
- Profile Crawl4AI extraction performance

## See Also

- [v.2.1 Webhooks](V2_1_FEATURES.md#webhooks)
- [Monitoring Dashboard](DASHBOARD_IMPLEMENTATION.md)
- [Crawl4AI Documentation](https://docs.crawl4ai.com/)
