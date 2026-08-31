# Docker Setup for Windows

## Step 1: Start Docker Desktop

### Option A: From Start Menu (Easiest)
1. Click **Start Menu** (Windows key)
2. Type: `docker`
3. Click **Docker Desktop**
4. Wait 30-60 seconds for it to start (watch taskbar for spinning icon → checkmark)

### Option B: From Command Line
```powershell
# In PowerShell:
& "C:\Program Files\Docker\Docker\Docker.exe"
```

## Step 2: Verify Docker is Running

Open **PowerShell** and run:
```powershell
docker --version
```

**Expected output:**
```
Docker version 26.0.0, build ...
```

If you get "command not found", Docker Desktop hasn't fully started yet. Wait 30 more seconds and try again.

## Step 3: Start the Scraping Platform

Once Docker is running, open **PowerShell** and navigate to the project:

```powershell
cd "C:\Users\StarUsb2400\Documents\Cline\Agentic Web Acquisition"
```

Then start the platform:

```powershell
docker compose up -d
```

**Expected output:**
```
[+] Building 2.3s (12/12) FINISHED
[+] Running 5/5
  ✓ Network internal Created
  ✓ redis Created
  ✓ crawl4ai Created
  ✓ orchestrator Created
  ✓ egress-proxy Created
```

## Step 4: Verify Services Started

Check if all services are running:

```powershell
docker compose ps
```

**Expected output:**
```
NAME            STATUS
redis           Up 2 minutes
crawl4ai        Up 2 minutes
orchestrator    Up 2 minutes
egress-proxy    Up 2 minutes
```

All should show **Up**.

## Step 5: Test the API

Open **PowerShell** and run:

```powershell
curl -Uri "http://localhost:8000/health" | ConvertFrom-Json | ConvertTo-Json
```

**Expected output:**
```json
{
  "status": "ok",
  "service": "orchestrator",
  "version": "2.3.0"
}
```

If you get "Cannot connect", services are still starting. Wait 30 seconds and try again.

## Step 6: Open Docs Interface

In your **browser**, open:

```
http://localhost:8001/docs
```

You should see the **Swagger UI** with all endpoints.

---

## Troubleshooting

### Problem: "docker: command not found"

**Solution:** Docker Desktop hasn't fully initialized.

1. Check if Docker Desktop is running (look for whale icon in taskbar)
2. If not, click Start Menu → `docker` → Launch
3. Wait 60 seconds for full startup
4. Try again

### Problem: "Cannot connect to Docker daemon"

**Solution:** Docker daemon isn't running.

1. Open Task Manager (Ctrl+Shift+Esc)
2. Look for "Docker Desktop" in Processes
3. If not there, start it from Start Menu
4. Wait 60 seconds

### Problem: "Port 8000/8001 already in use"

**Solution:** Another service is using the port.

**Option A: Stop the other service**
```powershell
# Find what's using port 8000
netstat -ano | findstr ":8000"

# Kill the process (replace PID with the number shown above)
taskkill /PID <PID> /F
```

**Option B: Use different ports**

Edit `docker-compose.yml` and change:
```yaml
ports:
  - "8001:8000"  # Change to "9000:8000"
  - "8000:8001"  # Change to "9001:8001"
```

Then restart:
```powershell
docker compose down
docker compose up -d
```

### Problem: "Out of memory" or "Disk space exhausted"

**Solution:** Docker needs more resources.

1. Right-click Docker Desktop icon (taskbar)
2. Click **Settings**
3. Click **Resources**
4. Increase **Memory** to 4GB or more
5. Click **Apply & Restart**
6. Wait 60 seconds for restart
7. Try again

---

## Next Steps

Once Docker is running and services are up:

1. Open browser: `http://localhost:8001/docs`
2. Read: [DOCS_VISUAL_GUIDE.md](./DOCS_VISUAL_GUIDE.md)
3. Start your first crawl!

---

## Stopping the Platform

When done, stop all services:

```powershell
docker compose down
```

This stops the services but keeps your data.

To also delete all data:

```powershell
docker compose down -v
```

---

## Quick Reference Commands

```powershell
# Start platform
docker compose up -d

# Check status
docker compose ps

# View logs
docker compose logs -f orchestrator

# Stop platform
docker compose down

# Restart platform
docker compose restart

# See all containers
docker ps -a

# Delete everything and start fresh
docker compose down -v
docker compose up -d
```

---

## You're Ready!

Once Docker Desktop is running and you see all services **Up**, open:

```
http://localhost:8001/docs
```

And follow [DOCS_VISUAL_GUIDE.md](./DOCS_VISUAL_GUIDE.md) for your first crawl.

Good luck! 🚀
