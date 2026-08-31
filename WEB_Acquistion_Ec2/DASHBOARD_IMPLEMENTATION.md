# v.2.1 Monitoring Dashboard Implementation Guide

## Overview

The v.2.1 Monitoring Dashboard provides **real-time visualization** of crawl operations through a WebSocket-based frontend and backend metrics collection system. The dashboard displays:

- Live page fetch counts and error rates
- CPU and memory utilization (from Crawl4AI)
- Browser pool status (available vs. in-use contexts)
- Throughput metrics (pages per minute)
- Cache hit rates
- Recent error log with details

## Architecture

### Dashboard Data Flow

```
Crawl Operations
  ↓
MonitoringHandler tracks:
  ├─ Pages fetched/failed
  ├─ Cache hits
  ├─ Recent errors (deque, max 20)
  └─ Updates to CPU/memory from Crawl4AI
  ↓
/api/monitor/health (HTTP GET) → snapshots current metrics
/api/monitor/ws (WebSocket) → streams metrics every 2.5s
  ↓
dashboard.js WebSocket client
  ├─ Connect with auto-reconnect (exponential backoff)
  ├─ Parse incoming metrics JSON
  ├─ Update DOM elements
  └─ Color-code status (green/orange/red)
  ↓
dashboard.html displays:
  ├─ Metric cards (pages, throughput, cache, cpu, memory)
  ├─ Browser pool visual (boxes for each context)
  ├─ Error list (most recent 20)
  ├─ Connection status indicator
  └─ Last update timestamp
```

## Static Assets

### Dashboard HTML

**File:** `orchestrator/static/dashboard.html`

**Features:**
- Responsive grid layout (auto-fits to screen size)
- Metric cards with progress bars (CPU/memory)
- Browser pool visual (40px boxes, green=active, gray=idle)
- Error list with timestamp and error details
- Connection status indicator (bottom-right)

**Sections:**

1. **Header** — Title, status indicator (pulse animation), last update time
2. **Metrics Grid** — 6 cards: Pages Fetched, Failed, Throughput, Cache Hit Rate, CPU %, Memory %
3. **Progress Bars** — Visual bars for CPU and memory (0-100%)
4. **Browser Pool** — Visual representation + stats (N active, M available)
5. **Error Section** — Recent errors with type, URL, timestamp
6. **Connection Status** — Fixed bottom-right indicator

### Dashboard JavaScript

**File:** `orchestrator/static/dashboard.js`

**Key Components:**

```javascript
class DashboardMonitor {
    constructor()
        // Initialize WebSocket connection
        // Set up reconnection state

    connect()
        // Create WebSocket to wss://host/api/monitor/ws
        // Handle onopen, onmessage, onerror, onclose

    attemptReconnect()
        // Exponential backoff: 1s → 2s → 4s → 8s → 16s (max 5 attempts)
        // Auto-reconnect on close or error

    updateDashboard()
        // Parse metrics JSON
        // Update all metric cards
        // Check thresholds for status color

    updateBrowserPool(poolMetrics)
        // Draw boxes for each browser context
        // Show warning if utilization > 80%

    updateErrorsList(errors)
        // Render error items (type, URL, timestamp)
        // Truncate to max 20 items
}
```

## Metrics Collection

### MonitoringHandler Service

**File:** `orchestrator/services/monitor_handler.py`

**API:**

```python
class MonitoringHandler:
    def record_page_fetch(url: str, success: bool, cache_hit: bool = False)
        # Increment pages_fetched or pages_failed
        # Increment cache_hits if cache_hit=True

    def record_error(url: str, error: str, error_type: str = "extraction")
        # Append to recent_errors deque (max 20)
        # Include timestamp, url, error message, error type

    def update_crawl4ai_metrics(crawl4ai_metrics: dict)
        # Proxy CPU and memory from Crawl4AI /monitor/health
        # Extract browser pool status (available, in_use, capacity)

    def get_current_metrics() -> dict
        # Return snapshot: timestamp, pages_fetched, pages_failed, cache_hits
        # Calculate cache_hit_rate, throughput_pages_per_min
        # Include cpu_percent, memory_percent, browser_pool, recent_errors

    def get_history() -> List[dict]
        # Return deque of metric snapshots (for future graphing)

    def get_error_summary() -> Dict[str, int]
        # Return error counts by type (e.g., {"timeout": 5, "network": 2})
```

### Integration with Crawl Operations

**In `crawl_v21.py` streaming/blocking handlers:**

```python
# On page fetch success
ctx.monitoring_handler.record_page_fetch(url, success=True, cache_hit=cached)

# On fetch failure
ctx.monitoring_handler.record_page_fetch(url, success=False)
ctx.monitoring_handler.record_error(url, str(error), error_type="network")

# Periodically update Crawl4AI metrics
crawl4ai_health = await ctx.crawl4ai.get_health()
ctx.monitoring_handler.update_crawl4ai_metrics(crawl4ai_health)
```

## WebSocket Endpoint

### Monitor Router

**File:** `orchestrator/routers/monitor.py`

**Endpoints:**

```
GET /api/monitor/health
    → Returns current metrics snapshot (JSON)
    → Example response:
    {
        "timestamp": "2026-05-15T10:30:00Z",
        "pages_fetched": 25,
        "pages_failed": 2,
        "cache_hits": 8,
        "cache_hit_rate": 0.32,
        "throughput_pages_per_min": 15.4,
        "cpu_percent": 45.2,
        "memory_percent": 62.1,
        "browser_pool": {
            "available": 2,
            "in_use": 3,
            "capacity": 5,
            "utilization_percent": 60.0
        },
        "recent_errors": [
            {
                "timestamp": "2026-05-15T10:29:55Z",
                "url": "https://example.com/fail",
                "error": "Connection timeout",
                "type": "network"
            }
        ]
    }

GET /api/monitor/history
    → Returns array of metric snapshots (for graphing)

GET /api/monitor/errors
    → Returns error summary by type
    → Example response:
    {
        "error_summary": {
            "network": 5,
            "timeout": 3,
            "extraction": 1
        }
    }

WebSocket /api/monitor/ws
    → Accept WebSocket connection
    → Send current metrics every 2.5 seconds
    → Auto-disconnects on client close or server error
```

**WebSocket Handler:**

```python
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ctx):
    await websocket.accept()
    try:
        while True:
            metrics = ctx.monitoring_handler.get_current_metrics()
            await websocket.send_json(metrics)
            await asyncio.sleep(2.5)
    except WebSocketDisconnect:
        ctx.logger.info("Dashboard client disconnected")
    except Exception as e:
        ctx.logger.error(f"WebSocket error: {e}")
        try:
            await websocket.close(code=1011, reason=str(e))
        except:
            pass
```

## Client Behavior

### WebSocket Connection

1. **Initial Connect**
   - Client connects to `wss://host/api/monitor/ws` (WSS on HTTPS, WS on HTTP)
   - Server accepts connection
   - Client ready to receive metrics

2. **Receiving Metrics**
   - Server sends JSON every 2.5 seconds
   - Client parses metrics object
   - Client updates DOM elements

3. **Auto-Reconnect on Disconnect**
   - If connection closes, client waits `reconnectDelay` (starts at 1s)
   - Double delay each retry: 1s → 2s → 4s → 8s → 16s (max 5 attempts)
   - After 5 failures, give up and show "Disconnected"

4. **Manual Reconnect**
   - User refreshes page or clicks reconnect button
   - Resets attempt counter and delay to 1s

### Status Indicator Colors

**dashboard.html** updates status color based on thresholds:

```javascript
if (m.memory_percent > 80 || m.cpu_percent > 80) {
    statusIndicator.className = 'status-indicator warning';  // Orange
} else if (m.memory_percent > 90 || m.cpu_percent > 90) {
    statusIndicator.className = 'status-indicator error';    // Red
} else {
    statusIndicator.className = 'status-indicator healthy';  // Green
}
```

**Thresholds:**
- **Green (Healthy):** CPU < 80% AND Memory < 80%
- **Orange (Warning):** CPU > 80% OR Memory > 80%
- **Red (Error):** CPU > 90% OR Memory > 90%

### Browser Pool Warning

```javascript
const utilization = poolMetrics.utilization_percent || 0;
if (utilization > 80) {
    warning.style.display = 'block';  // Show "High utilization" warning
} else {
    warning.style.display = 'none';
}
```

## Mounting in FastAPI

**In `orchestrator/main.py`:**

```python
from fastapi.staticfiles import StaticFiles
from pathlib import Path

# Mount dashboard static assets
static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/dashboard", StaticFiles(directory=static_dir, html=True), name="dashboard")
    logger.info("Dashboard mounted at /dashboard")
```

**Access the dashboard:**
- Open browser: `http://localhost:8000/dashboard/`
- WebSocket will auto-connect to `ws://localhost:8000/api/monitor/ws`

## Metrics Exported

### Page Fetch Metrics

```json
{
    "pages_fetched": 25,
    "pages_failed": 2,
    "cache_hits": 8,
    "cache_hit_rate": 0.32,
    "throughput_pages_per_min": 15.4
}
```

**Calculation:**
- `cache_hit_rate = cache_hits / pages_fetched` (0.0 if no pages)
- `throughput = total_pages / 60` (normalized to per-minute)

### Resource Metrics

```json
{
    "cpu_percent": 45.2,
    "memory_percent": 62.1,
    "browser_pool": {
        "available": 2,
        "in_use": 3,
        "capacity": 5,
        "utilization_percent": 60.0
    }
}
```

**Sourced from:**
- CPU/memory: Proxied from Crawl4AI `/monitor/health` endpoint
- Browser pool: Proxied from Crawl4AI browser context manager

### Error Metrics

```json
{
    "recent_errors": [
        {
            "timestamp": "2026-05-15T10:29:55Z",
            "url": "https://example.com/fail",
            "error": "Connection timeout",
            "type": "network"
        }
    ]
}
```

**Error Types:**
- `network` — Connection errors, timeouts, DNS failures
- `extraction` — HTML parsing, format conversion failures
- `timeout` — Page load timeout
- `auth` — Authentication failures
- Other application-specific types

## Testing

### Unit Tests

**File:** `tests/test_v21_integration.py::TestMonitoringHandler`

```bash
pytest tests/test_v21_integration.py::TestMonitoringHandler -v
```

### Manual Testing

1. **Start server:**
   ```bash
   docker-compose up
   ```

2. **Open dashboard in browser:**
   ```
   http://localhost:8000/dashboard/
   ```

3. **Start a crawl in another terminal:**
   ```bash
   curl -X POST http://localhost:8000/api/crawl \
     -H "Content-Type: application/json" \
     -d '{"seed_url":"https://example.com","stream":true,"max_pages":10}'
   ```

4. **Watch metrics update in real-time** (every 2.5s)

### Testing WebSocket Connection

```bash
# Use websocat to test WebSocket
websocat ws://localhost:8000/api/monitor/ws | jq .

# Will output JSON metrics every 2.5 seconds
```

## Performance Tuning

### WebSocket Update Interval

**Current:** 2.5 seconds per update

**Trade-offs:**
- Faster updates (1s): More network traffic, higher CPU
- Slower updates (5s): Lower overhead, less responsive

**Recommendation:** Keep at 2.5s for balance

### Metric History Retention

**Current:** 120 entries (5 minutes at 2.5s intervals)

**To change:**
```python
self.history = deque(maxlen=240)  # 10 minutes
```

**Impact:** More memory for storing history, more data for graphing

### Error Deque Size

**Current:** 20 most recent errors

**To increase:**
```python
self.recent_errors = deque(maxlen=50)
```

**Impact:** More storage, fuller error log visibility

## Deployment Considerations

### Load Balancer Configuration

WebSocket requires connection upgrade:

```nginx
location /api/monitor/ws {
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 86400;
    proxy_pass http://orchestrator:8000;
}
```

### HTTPS/WSS

Dashboard auto-detects secure protocol:

```javascript
const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
const url = `${protocol}//${window.location.host}/api/monitor/ws`;
```

### Horizontal Scaling

Each orchestrator instance publishes its own metrics:
- Instance A: `/api/monitor/ws` → Instance A metrics
- Instance B: `/api/monitor/ws` → Instance B metrics

**Recommendation:** Deploy separate dashboard per instance or use reverse proxy to aggregate

### CORS Headers

If dashboard served from different origin:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://dashboard.example.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## Troubleshooting

**Issue:** Dashboard shows "Disconnected"

- Check WebSocket endpoint is reachable: `curl -i -N -H "Connection: Upgrade" -H "Upgrade: websocket" http://localhost:8000/api/monitor/ws`
- Check browser console for JavaScript errors
- Verify proxy_buffering is off in load balancer

**Issue:** Metrics are stale (not updating)

- Verify /api/monitor/ws is receiving data: watch server logs
- Check client WebSocket readyState: open browser console, type `window.dashboard.ws.readyState`
- Restart WebSocket connection: refresh page

**Issue:** High memory usage in dashboard**

- Reduce metric history retention: change `maxlen=120` to `maxlen=60`
- Reduce error deque size: change `maxlen=20` to `maxlen=10`

## Future Enhancements

1. **Graphing Library Integration** (Chart.js, Plotly)
   - Historical throughput graphs
   - CPU/memory timeline
   - Error trend analysis

2. **Alerting System**
   - Email/Slack alerts on high resource usage
   - Alert configuration UI

3. **Multi-Instance Aggregation**
   - Centralized dashboard for all orchestrator instances
   - Aggregate metrics (total pages, combined errors)

4. **Export Functionality**
   - CSV export of metrics history
   - PDF report generation

5. **Custom Dashboards**
   - User-defined metric aggregations
   - Filtered error views by type

## See Also

- [v.2.1 Webhooks](V2_1_FEATURES.md#webhooks)
- [Streaming Implementation](STREAMING_IMPLEMENTATION.md)
- [Monitoring Handler API](orchestrator/services/monitor_handler.py)
- [Monitor Router](orchestrator/routers/monitor.py)
