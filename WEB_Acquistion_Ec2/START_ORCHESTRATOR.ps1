# Start Orchestrator on port 8001
# Requires: Redis Cloud URL configured in .env

param(
    [int]$Port = 8001
)

$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Orchestrator on port $Port..." -ForegroundColor Cyan
Write-Host "Project: $projectPath" -ForegroundColor Gray
Write-Host ""

cd $projectPath

# Check .env
if (-not (Test-Path ".env")) {
    Write-Host "✗ .env file not found!" -ForegroundColor Red
    exit 1
}

# Extract REDIS_URL from .env
$redisUrl = (Select-String 'REDIS_URL=' .env | Select-Object -First 1).Line -replace 'REDIS_URL=', ''
if ($redisUrl -match "host|password" -or $redisUrl -eq "") {
    Write-Host "⚠ REDIS_URL in .env is not configured!" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Steps to fix:" -ForegroundColor Cyan
    Write-Host "1. Go to https://redis.com/try-free/" -ForegroundColor White
    Write-Host "2. Create a free database" -ForegroundColor White
    Write-Host "3. Copy the connection URL" -ForegroundColor White
    Write-Host "4. Update .env: REDIS_URL=redis://default:your-password@your-host:19000/0" -ForegroundColor White
    Write-Host ""
    exit 1
}

Write-Host "Redis URL: $($redisUrl.Substring(0, [Math]::Min(50, $redisUrl.Length)))..." -ForegroundColor Gray
Write-Host ""

# Start orchestrator
Write-Host "Starting Uvicorn..." -ForegroundColor Yellow
python -m uvicorn orchestrator.main:app --host 0.0.0.0 --port $Port --reload
