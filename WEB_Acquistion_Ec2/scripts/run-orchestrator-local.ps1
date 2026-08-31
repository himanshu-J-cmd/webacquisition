# Run orchestrator on the host (Chromium via Playwright/Crawl4AI).
# Docker stack must be up without the orchestrator container:
#   docker compose -f docker-compose.yml -f docker-compose.local-orchestrator.yml up -d

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# Short path avoids Windows MAX_PATH errors during crawl4ai/numpy install
$VenvDir = if ($env:ORCHESTRATOR_VENV) { $env:ORCHESTRATOR_VENV } else { "C:\venvs\ldparts-orchestrator" }
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $VenvDir) | Out-Null
    Write-Host "Creating venv at $VenvDir ..."
    python -m venv $VenvDir
}

Write-Host "Installing orchestrator requirements ..."
& $VenvPython -m pip install -r (Join-Path $ProjectRoot "orchestrator\requirements.txt")

Write-Host "Installing egress-proxy requirements (venv, optional) ..."
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $VenvPython -m pip install -r (Join-Path $ProjectRoot "egress_proxy\requirements.txt") 2>$null | Out-Null
$ErrorActionPreference = $prevEap

Write-Host "Installing Playwright Chromium ..."
& $VenvPython -m playwright install chromium

Write-Host "Running crawl4ai-setup (if available) ..."
$hasSetupModule = & $VenvPython -c "import importlib.util; print(importlib.util.find_spec('crawl4ai.setup') is not None)" 2>$null
if ($hasSetupModule -eq "True") {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $VenvPython -m crawl4ai.setup 2>$null | Out-Null
    } finally {
        $ErrorActionPreference = $prevEap
    }
} else {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        if (Get-Command crawl4ai-setup -ErrorAction SilentlyContinue) {
            & crawl4ai-setup 2>$null | Out-Null
        } else {
            Write-Host "Skipping crawl4ai setup (not provided by installed crawl4ai package)."
        }
    } catch {
        Write-Host "Skipping crawl4ai setup (optional step failed)."
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

$EnvExample = Join-Path $ProjectRoot "env.local-orchestrator.example"
$EnvFile = Join-Path $ProjectRoot ".env"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created .env from env.local-orchestrator.example"
}

New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "cache\l1") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "cache\l2") | Out-Null

$env:PYTHONPATH = $ProjectRoot

# When egress proxy is enabled locally, trust mitmproxy CA (venv certs + user store).
$proxyEnable = (Get-Content $EnvFile -ErrorAction SilentlyContinue | Where-Object { $_ -match '^\s*EGRESS_PROXY_ENABLE_LOCAL\s*=\s*true' })
$proxyUrl = (Get-Content $EnvFile -ErrorAction SilentlyContinue | Where-Object { $_ -match '^\s*EGRESS_PROXY_URL\s*=\s*https?://' })
if ($env:EGRESS_PROXY_ENABLE_LOCAL -eq "true" -or ($proxyEnable -and $proxyUrl)) {
    Write-Host "Egress proxy enabled - installing mitmproxy CA into venv ..."
    & (Join-Path $ProjectRoot "scripts\install-egress-proxy-ca.ps1") -VenvDir $VenvDir
    $certPem = Join-Path $VenvDir "certs\mitmproxy-ca-cert.pem"
    $bundle = Join-Path $VenvDir "certs\ca-bundle.crt"
    if (Test-Path $bundle) {
        $env:SSL_CERT_FILE = $bundle
        $env:REQUESTS_CA_BUNDLE = $bundle
    }
    if (Test-Path $certPem) {
        $env:MITMPROXY_CA_CERT = $certPem
        $env:EGRESS_PROXY_CA_TRUSTED = "true"
        $env:ORCHESTRATOR_VENV = $VenvDir
    }
}

Write-Host "Starting orchestrator on http://127.0.0.1:8001 (PYTHONPATH=$ProjectRoot)"
& $VenvPython -m uvicorn orchestrator.main:app --host 0.0.0.0 --port 8001
