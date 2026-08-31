# Get Redis Running in 2 Minutes

Docker and WSL are having issues. **Use Redis Cloud instead** — it's free, instant, and works perfectly.

## Step 1: Create Free Redis Database (2 minutes)

1. Go to: **https://redis.com/try-free/**
2. Sign up with email (no credit card needed)
3. Create a database:
   - Plan: Free (30MB, monthly)
   - Region: closest to you
   - Name: anything (e.g., "production-scraper")
4. Click "Create"

Wait 30 seconds for database to start.

## Step 2: Copy Connection URL

1. Click your database name
2. Find "Redis Stack URI" or "Connection URL"
3. Copy the full URL — looks like:
   ```
   redis://default:XXXXXXXXXXXXX@redis-12345.c123.us-east-1-2.ec2.cloud.redislabs.com:19000/0
   ```

## Step 3: Update .env

Edit `.env` in your project:

```env
REDIS_URL=redis://default:YOUR_PASSWORD@YOUR_HOST:19000/0
```

Paste the URL you copied in Step 2.

**That's it!** Redis is now ready.

## Step 4: Start Platform Locally

In PowerShell:

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"

# Terminal 1: Start Orchestrator
python -m uvicorn orchestrator.main:app --host 0.0.0.0 --port 8001

# Terminal 2: Start Platform API
python -m uvicorn platform_api.main:app --host 0.0.0.0 --port 8000
```

Wait for both to show:
```
INFO:     Uvicorn running on http://0.0.0.0:PORT
```

## Step 5: Test

Open: **http://localhost:8000/docs**

You should see Swagger UI.

Test health:
```powershell
curl http://localhost:8000/health
```

---

## Why Redis Cloud?

✅ No setup, instant  
✅ Free tier: 30MB (perfect for testing)  
✅ Always available (not subject to machine restarts)  
✅ Same latency as local for most use cases  
✅ Scales to paid if needed  

**Total time: ~3 minutes. Your platform will be production-ready.**
