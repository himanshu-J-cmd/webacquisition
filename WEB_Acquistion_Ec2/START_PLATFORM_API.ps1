# Start Platform API on port 8000
# Requires: Orchestrator running on port 8001 and Redis configured

param(
    [int]$Port = 8000
)

$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Platform API on port $Port..." -ForegroundColor Cyan
Write-Host "Project: $projectPath" -ForegroundColor Gray
Write-Host ""
Write-Host "Prerequisites:" -ForegroundColor Yellow
Write-Host "  ✓ Redis configured in .env" -ForegroundColor Gray
Write-Host "  ✓ Orchestrator running on port 8001" -ForegroundColor Gray
Write-Host ""

cd $projectPath

# Check orchestrator is running
Write-Host "Checking orchestrator..." -ForegroundColor Yellow
$orchCheck = try {
    $response = curl -s -m 2 http://localhost:8001/health 2>&1
    if ($response -match "ok") { "ok" } else { "fail" }
} catch { "fail" }

if ($orchCheck -eq "ok") {
    Write-Host "✓ Orchestrator is running" -ForegroundColor Green
} else {
    Write-Host "✗ Orchestrator not responding on port 8001" -ForegroundColor Red
    Write-Host "Start it first with: powershell ./START_ORCHESTRATOR.ps1" -ForegroundColor Cyan
    exit 1
}

Write-Host ""
Write-Host "Starting Uvicorn on port $Port..." -ForegroundColor Yellow
python -m uvicorn platform_api.main:app --host 0.0.0.0 --port $Port --reload
