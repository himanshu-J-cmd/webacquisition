# Run the Platform Locally (No Docker)

If Docker is having issues, run the orchestrator directly with Python.

## Step 1: Set Up Redis Cloud (Free)

1. Go to **https://redis.com/try-free/**
2. Sign up (free account)
3. Create a free database (30MB, no credit card needed)
4. Copy your connection URL: `redis://default:password@host:19000/0`

## Step 2: Update `.env` File

Edit `.env` in this directory:

```env
REDIS_URL=redis://default:YOUR_PASSWORD@YOUR_HOST.redis.cloud.com:19000/0
```

Replace `YOUR_PASSWORD` and `YOUR_HOST` with values from Redis Cloud.

## Step 3: Install Python Dependencies

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"

# Install only core deps (skip browser/egress which need Docker)
pip install --quiet fastapi uvicorn redis pydantic anthropic openai crawl4ai
```

## Step 4: Start the Orchestrator

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"
python -m uvicorn orchestrator.main:app --host 0.0.0.0 --port 8001 --reload
```

**Expected output:**
```
INFO:     Uvicorn running on http://0.0.0.0:8001
INFO:     Application startup complete
```

## Step 5: Open the Docs Interface

**Browser:** http://localhost:8001/docs

You should see the Swagger UI with all endpoints.

## Step 6: Test the API

```powershell
curl http://localhost:8001/health
```

**Expected response:**
```json
{
  "status": "ok",
  "service": "orchestrator",
  "version": "2.4.0"
}
```

Get a JWT for protected routes:

```powershell
$token = (Invoke-RestMethod -Method Post http://localhost:8001/auth/token `
  -ContentType "application/json" `
  -Body '{"username":"operator","password":"password"}').access_token
```

---

## What Works

✅ `/scrape` — Single URL extraction (JWT required)
✅ `/api/discover` — Universal product discovery (JWT required)
✅ `/enrich` — LLM enrichment (JWT required)
✅ Swagger UI docs at `/docs`  

## What Doesn't Work (Needs Docker)

❌ `/crawl` — Requires browser-service container
❌ `/authenticate` — Requires browser-service

---

## Troubleshooting

### "Connection refused" (Redis)
- Check your Redis URL is correct in `.env`
- Test: `redis-cli -u "redis://default:pass@host:19000"` (if redis-cli installed)

### "ModuleNotFoundError: No module named 'browser_service'"
- Normal — browser-service runs in Docker only
- Single-URL scraping with `/scrape` works when you provide a JWT

### Disk space issues
- You're low on disk. Free up space or use only critical dependencies:
  ```powershell
  pip install --quiet fastapi uvicorn redis pydantic crawl4ai httpx
  ```

---

## Using the API from Here

Once the orchestrator is running on `http://localhost:8001`, follow the guides:

- **[DOCS_VISUAL_GUIDE.md](./DOCS_VISUAL_GUIDE.md)** — Step-by-step with Swagger UI
- **[SWAGGER_UI_TUTORIAL.md](./SWAGGER_UI_TUTORIAL.md)** — Complete tutorial
- **[ECOMMERCE_CRAWLING_GUIDE.md](./ECOMMERCE_CRAWLING_GUIDE.md)** — Real-world examples

---

## Next: Get Redis Cloud Free Account

1. Visit: https://redis.com/try-free/
2. Sign up (email, 1-click signup)
3. Create database (choose "Free" plan)
4. Copy the connection URL
5. Paste into `.env` file
6. Run the orchestrator

**That's it!** The platform will be fully functional for single-URL scraping.
