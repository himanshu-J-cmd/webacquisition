# Production-scale local setup (single instance, no Docker)
# Runs Redis + Orchestrator + Platform API locally

$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONPATH = "$projectPath;$env:PYTHONPATH"

Write-Host "════════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  Production-Scale Web Acquisition Platform (Local)" -ForegroundColor Cyan
Write-Host "════════════════════════════════════════════════════════════════" -ForegroundColor Cyan

# ─────────────────────────────────────────────────────────────────────────────
# Step 1: Check Redis
# ─────────────────────────────────────────────────────────────────────────────

Write-Host "`n[1/4] Checking Redis..." -ForegroundColor Yellow

$redisRunning = $false
try {
    $testConnection = python -c "import redis; r = redis.Redis(host='127.0.0.1', port=6379, decode_responses=True); r.ping(); print('OK')" 2>&1
    if ($testConnection -eq "OK") {
        Write-Host "✓ Redis is running on localhost:6379" -ForegroundColor Green
        $redisRunning = $true
    }
} catch {}

if (-not $redisRunning) {
    Write-Host "✗ Redis not running" -ForegroundColor Red
    Write-Host ""
    Write-Host "Option A: Run Redis in WSL (recommended)" -ForegroundColor Cyan
    Write-Host "  1. Open PowerShell as Administrator"
    Write-Host "  2. Run: wsl sudo apt-get install redis-server"
    Write-Host "  3. Run: wsl redis-server --bind 0.0.0.0"
    Write-Host "  4. Keep that terminal open, then run this script again"
    Write-Host ""
    Write-Host "Option B: Use Redis Cloud (free tier)" -ForegroundColor Cyan
    Write-Host "  1. Visit https://redis.com/try-free/"
    Write-Host "  2. Create free database"
    Write-Host "  3. Update .env: REDIS_URL=redis://default:password@host:port/0"
    Write-Host ""
    exit 1
}

# ─────────────────────────────────────────────────────────────────────────────
# Step 2: Install Python dependencies
# ─────────────────────────────────────────────────────────────────────────────

Write-Host "`n[2/4] Installing dependencies..." -ForegroundColor Yellow

$requiredPackages = @(
    "fastapi==0.115.5",
    "uvicorn[standard]==0.32.1",
    "pydantic==2.10.3",
    "pydantic-settings==2.6.1",
    "httpx==0.28.1",
    "redis==5.2.1",
    "boto3==1.35.36",
    "aioboto3==13.2.0",
    "python-dotenv==1.0.1",
    "openai==1.57.4",
    "anthropic==0.40.0",
    "tenacity==9.0.0",
    "aiofiles==24.1.0",
    "crawl4ai==0.3.746",
    "trafilatura==1.6.3",
    "readability-lxml==0.8.1",
    "html2text==2024.2.26"
)

pip install --quiet @requiredPackages 2>&1 | Where-Object {$_ -match "error|Error|ERROR"} | ForEach-Object {
    Write-Host "✗ $_" -ForegroundColor Red
}

Write-Host "✓ Dependencies installed" -ForegroundColor Green

# ─────────────────────────────────────────────────────────────────────────────
# Step 3: Load environment
# ─────────────────────────────────────────────────────────────────────────────

Write-Host "`n[3/4] Loading environment..." -ForegroundColor Yellow

$envFile = Join-Path $projectPath ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match "^([^=]+)=(.*)$") {
            $varName = $matches[1].Trim()
            $varValue = $matches[2].Trim()
            if ($varValue -match '^["''](.*)["'']$') {
                $varValue = $matches[1]
            }
            [Environment]::SetEnvironmentVariable($varName, $varValue, "Process")
        }
    }
    Write-Host "✓ Environment loaded from .env" -ForegroundColor Green
} else {
    Write-Host "⚠ .env not found, using defaults" -ForegroundColor Yellow
    $env:REDIS_URL = "redis://localhost:6379/0"
    $env:CACHE_BACKEND = "local_fs"
    $env:CACHE_LOCAL_DIR = "$projectPath\cache"
    $env:LOG_LEVEL = "INFO"
    $env:ENVIRONMENT = "production"
    $env:ADMIN_API_KEY = "dev-key-12345"
}

Write-Host "  REDIS_URL: $env:REDIS_URL" -ForegroundColor Gray
Write-Host "  CACHE_BACKEND: $env:CACHE_BACKEND" -ForegroundColor Gray
Write-Host "  ENVIRONMENT: $env:ENVIRONMENT" -ForegroundColor Gray

# ─────────────────────────────────────────────────────────────────────────────
# Step 4: Start services
# ─────────────────────────────────────────────────────────────────────────────

Write-Host "`n[4/4] Starting services..." -ForegroundColor Yellow
Write-Host ""

Write-Host "Starting Orchestrator (port 8001)..." -ForegroundColor Cyan
Write-Host "Starting Platform API (port 8000)..." -ForegroundColor Cyan
Write-Host ""

$orchestratorScript = @"
import sys
sys.path.insert(0, '$projectPath')

import asyncio
import uvicorn
from orchestrator.main import app as orchestrator_app

if __name__ == "__main__":
    uvicorn.run(
        orchestrator_app,
        host="0.0.0.0",
        port=8001,
        reload=False,
        log_level="info"
    )
"@

$platformApiScript = @"
import sys
sys.path.insert(0, '$projectPath')

import asyncio
import uvicorn
from platform_api.main import app as api_app

if __name__ == "__main__":
    uvicorn.run(
        api_app,
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info"
    )
"@

# Start orchestrator in background
$orchestratorFile = Join-Path $env:TEMP "start_orchestrator.py"
$orchestratorScript | Out-File -Encoding UTF8 $orchestratorFile
Start-Process python -ArgumentList $orchestratorFile -WindowStyle Minimized -PassThru | Out-Null

Start-Sleep -Seconds 2

# Start platform API in background
$platformFile = Join-Path $env:TEMP "start_platform_api.py"
$platformApiScript | Out-File -Encoding UTF8 $platformFile
Start-Process python -ArgumentList $platformFile -WindowStyle Minimized -PassThru | Out-Null

Start-Sleep -Seconds 2

# ─────────────────────────────────────────────────────────────────────────────
# Status
# ─────────────────────────────────────────────────────────────────────────────

Write-Host "════════════════════════════════════════════════════════════════" -ForegroundColor Green
Write-Host "✓ Services running!" -ForegroundColor Green
Write-Host "════════════════════════════════════════════════════════════════" -ForegroundColor Green
Write-Host ""
Write-Host "📡 APIs:" -ForegroundColor Cyan
Write-Host "   Platform API:  http://localhost:8000" -ForegroundColor White
Write-Host "   Orchestrator:  http://localhost:8001" -ForegroundColor White
Write-Host ""
Write-Host "📚 Documentation:" -ForegroundColor Cyan
Write-Host "   Swagger UI:    http://localhost:8000/docs" -ForegroundColor White
Write-Host "   ReDoc:         http://localhost:8000/redoc" -ForegroundColor White
Write-Host ""
Write-Host "🔧 Redis:" -ForegroundColor Cyan
Write-Host "   URL: $env:REDIS_URL" -ForegroundColor White
Write-Host ""
Write-Host "Press CTRL+C to stop all services" -ForegroundColor Yellow
Write-Host ""

# Keep main process alive
while ($true) {
    Start-Sleep -Seconds 10
}
