# Test egress-proxy locally — mirrors cloud browser path through mitmproxy.
# Prerequisites: docker compose up (redis + egress-proxy at least).
#
# Usage:
#   .\scripts\test-egress-proxy-local.ps1
#   .\scripts\test-egress-proxy-local.ps1 -TargetUrl "https://kiatechinfo.snapon.com/"

param(
    [string]$TargetUrl = "https://example.com",
    [string]$OrchUrl = "http://127.0.0.1:8001",
    [int]$TimeoutSec = 120
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot

Write-Host "=== Egress proxy local test ===" -ForegroundColor Cyan
Write-Host "Target: $TargetUrl"
Write-Host ""

# 1. Docker egress-proxy container
Write-Host "[1/4] Checking egress-proxy container..." -ForegroundColor Yellow
$proxyStatus = docker compose -f (Join-Path $ProjectRoot "docker-compose.yml") ps egress-proxy --format "{{.Status}}" 2>$null
if (-not $proxyStatus -or $proxyStatus -notmatch "Up") {
    Write-Host "FAIL: egress-proxy container is not running. Run: docker compose up -d egress-proxy redis" -ForegroundColor Red
    exit 1
}
Write-Host "OK: egress-proxy is $proxyStatus" -ForegroundColor Green

# 2. curl through proxy (no browser)
Write-Host "[2/4] curl through mitmproxy (localhost:8080)..." -ForegroundColor Yellow
# -k: mitmproxy presents its own cert (same as Playwright ignore_https_errors)
$curlOut = curl.exe -sk -o NUL -w "%{http_code}" -x http://localhost:8080 --max-time 20 $TargetUrl 2>&1
if ($LASTEXITCODE -ne 0 -or $curlOut -notmatch "^\d{3}$") {
    Write-Host "FAIL: curl via proxy failed (exit=$LASTEXITCODE, output=$curlOut)" -ForegroundColor Red
    exit 1
}
Write-Host "OK: curl via proxy returned HTTP $curlOut" -ForegroundColor Green

# 3. Orchestrator health
Write-Host "[3/4] Orchestrator health..." -ForegroundColor Yellow
try {
    $health = Invoke-RestMethod -Uri "$OrchUrl/health" -TimeoutSec 10
    if ($health.status -ne "ok") {
        Write-Host "FAIL: orchestrator health status=$($health.status)" -ForegroundColor Red
        exit 1
    }
} catch {
    Write-Host "FAIL: orchestrator not reachable at $OrchUrl - start with EGRESS_PROXY_ENABLE_LOCAL=true" -ForegroundColor Red
    Write-Host $_.Exception.Message
    exit 1
}
Write-Host "OK: orchestrator healthy" -ForegroundColor Green

# 4. Scrape through orchestrator (Crawl4AI + proxy, same path as cloud)
Write-Host "[4/4] POST /scrape via orchestrator (browser through egress-proxy)..." -ForegroundColor Yellow
$tokenBody = @{ username = "admin"; password = "admin-password" } | ConvertTo-Json
$token = (Invoke-RestMethod -Uri "$OrchUrl/auth/token" -Method POST -Body $tokenBody -ContentType "application/json").access_token
$headers = @{
    Authorization = "Bearer $token"
    "Content-Type"  = "application/json"
}
$scrapeBody = @{
    url            = $TargetUrl
    formats        = @("html")
    browser_mode   = "default"
    headless       = $true
    cache_mode     = "skip_all"
    timeout_ms     = 90000
} | ConvertTo-Json -Depth 5

try {
    $resp = Invoke-RestMethod -Uri "$OrchUrl/scrape" -Method POST -Headers $headers -Body $scrapeBody -TimeoutSec $TimeoutSec
    $htmlLen = ($resp.document.html | Measure-Object -Character).Characters
    if ($htmlLen -lt 100) {
        Write-Host "FAIL: scrape returned too little HTML ($htmlLen chars)" -ForegroundColor Red
        exit 1
    }
    Write-Host "OK: scrape succeeded ($htmlLen chars HTML)" -ForegroundColor Green
} catch {
    $detail = $_.ErrorDetails.Message
    Write-Host "FAIL: scrape error" -ForegroundColor Red
    Write-Host $detail
    if ($detail -match "ERR_TUNNEL|ERR_PROXY") {
        Write-Host ""
        Write-Host "Diagnosis: proxy tunnel failure - egress-proxy infra/path issue (same class as cloud error)." -ForegroundColor Magenta
    }
    exit 1
}

Write-Host ""
Write-Host "PASS: egress-proxy code path works locally. Cloud failures are likely infra (ECS/NAT/SG), not app logic." -ForegroundColor Green
