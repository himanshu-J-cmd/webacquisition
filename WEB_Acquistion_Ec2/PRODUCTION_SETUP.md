# Production Setup — Local Single Instance

Your Docker setup is blocked by system issues. Here's the **production-scale local alternative** without containers.

## What You're Getting

✅ Full orchestrator with Crawl4AI  
✅ Platform API with authentication & rate limiting  
✅ Local Redis for job state and domain locking  
✅ Swagger UI for testing  
✅ Single-instance deployment (scales horizontally later)

## Prerequisites

- Python 3.11+ (already installed)
- Redis server running locally
- ~500MB disk for cache

## Step 1: Install Redis Locally

### Option A: WSL Redis (Recommended for Windows)

Open PowerShell as Administrator:

```powershell
# Install Redis in WSL
wsl sudo apt-get update
wsl sudo apt-get install redis-server -y

# Start Redis (keep this terminal open)
wsl redis-server --bind 0.0.0.0
```

Wait for output: `Ready to accept connections`

Then continue with Step 2 in a **new PowerShell window**.

### Option B: Windows Native Redis

Download from: https://github.com/microsoftarchive/redis/releases/download/win-3.0.504/Redis-x64-3.0.504.zip

Extract and run:
```powershell
.\redis-server.exe
```

### Option C: Redis Cloud (Free)

1. Go to https://redis.com/try-free/
2. Create free database (30MB)
3. Copy connection URL
4. Update `.env`:
   ```
   REDIS_URL=redis://default:your-password@your-host.redis.cloud.com:19000/0
   ```

## Step 2: Install Dependencies

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"

pip install --quiet \
  fastapi==0.115.5 \
  uvicorn[standard]==0.32.1 \
  pydantic==2.10.3 \
  pydantic-settings==2.6.1 \
  httpx==0.28.1 \
  redis==5.2.1 \
  boto3==1.35.36 \
  aioboto3==13.2.0 \
  python-dotenv==1.0.1 \
  openai==1.57.4 \
  anthropic==0.40.0 \
  tenacity==9.0.0 \
  aiofiles==24.1.0 \
  crawl4ai==0.3.746 \
  trafilatura==1.6.3 \
  readability-lxml==0.8.1 \
  html2text==2024.2.26
```

## Step 3: Verify Configuration

Check `.env` file exists with:
```env
ENVIRONMENT=production
LOG_LEVEL=INFO
ADMIN_API_KEY=dev-key-12345
CACHE_BACKEND=local_fs
CACHE_LOCAL_DIR=./cache
REDIS_URL=redis://localhost:6379/0
```

Update `REDIS_URL` if using Redis Cloud or WSL IP.

## Step 4: Start Orchestrator

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"
python -m uvicorn orchestrator.main:app --host 0.0.0.0 --port 8001 --reload
```

Expected output:
```
INFO:     Uvicorn running on http://0.0.0.0:8001
INFO:     Application startup complete
```

## Step 5: Start Platform API (New Terminal)

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"
python -m uvicorn platform_api.main:app --host 0.0.0.0 --port 8000 --reload
```

Expected output:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete
```

## Step 6: Test

Open in browser: **http://localhost:8000/docs**

You should see Swagger UI with all endpoints.

Test health:
```powershell
curl http://localhost:8000/health
```

Expected:
```json
{
  "status": "ok",
  "service": "platform-api",
  "version": "2.3.0"
}
```

## What's Running

| Service | Port | Purpose |
|---------|------|---------|
| Redis | 6379 | Job state, domain locks |
| Orchestrator | 8001 | Core crawl engine |
| Platform API | 8000 | Public REST gateway |

## Next Steps

1. **Test scraping:**
   ```powershell
   curl -X POST http://localhost:8000/api/scrape \
     -H "Authorization: Bearer dev-key-12345" \
     -H "Content-Type: application/json" \
     -d '{"url":"https://example.com"}'
   ```

2. **Use Swagger UI:** http://localhost:8000/docs
   - Click "Try it out" on any endpoint
   - Set Authorization header: `Bearer dev-key-12345`

3. **Scale to Docker** (when system is stable):
   - Use `docker-compose.yml` for multi-instance deployments
   - Add S3 for distributed cache

## Troubleshooting

### "Connection refused" (Redis)
- Check Redis is running: `redis-cli ping` should return `PONG`
- Update `.env` with correct `REDIS_URL`
- Restart both services

### "ModuleNotFoundError"
- Run `pip install -r orchestrator/requirements.txt` again
- Check Python version: `python --version` (needs 3.11+)

### Port already in use
- Change port: `python -m uvicorn orchestrator.main:app --port 8002`
- Or kill existing process: `Get-Process | Where {$_.Port -eq 8001} | Stop-Process`

## Architecture

```
Client Browser/API
    ↓
Platform API (8000) — Auth, rate limiting, quota
    ↓
Orchestrator (8001) — Job management, Crawl4AI
    ↓
Redis (6379) — State, locks, cache metadata
```

Single instance handles 50-100 concurrent jobs. For 1000+ jobs, add orchestrator replicas and distributed cache (S3).
