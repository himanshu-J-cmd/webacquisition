# Export mitmproxy CA from egress-proxy container; install into venv + Windows user trust.
# No Administrator required (uses certutil -user).
#
# Why: mitmproxy intercepts HTTPS and re-signs with its own CA. Without trusting that CA,
# headed Chromium shows "Not secure" even though scraping works (ignore_https_errors).

param(
    [string]$VenvDir = $(if ($env:ORCHESTRATOR_VENV) { $env:ORCHESTRATOR_VENV } else { "C:\venvs\ldparts-orchestrator" })
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ContainerName = "web-acquisition-platform-egress-proxy-1"
$CertDir = Join-Path $VenvDir "certs"
$CertPem = Join-Path $CertDir "mitmproxy-ca-cert.pem"
$CertCer = Join-Path $CertDir "mitmproxy-ca-cert.cer"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "=== Install egress-proxy (mitmproxy) CA ===" -ForegroundColor Cyan

$running = docker ps --filter "name=$ContainerName" --format "{{.Names}}" 2>$null
if (-not $running) {
    Write-Host "FAIL: Start egress-proxy first: docker compose up -d egress-proxy" -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path $CertDir | Out-Null

Write-Host "Exporting CA from container..." -ForegroundColor Yellow
docker cp "${ContainerName}:/home/appuser/.mitmproxy/mitmproxy-ca-cert.pem" $CertPem
docker cp "${ContainerName}:/home/appuser/.mitmproxy/mitmproxy-ca-cert.cer" $CertCer
Write-Host "Saved: $CertPem" -ForegroundColor Green

if (Test-Path $VenvPython) {
    Write-Host "Building combined CA bundle in venv (certifi + mitmproxy)..." -ForegroundColor Yellow
    & $VenvPython -c @"
import certifi, pathlib
cert_dir = pathlib.Path(r'$CertDir')
mitm = (certifi.where(), cert_dir / 'mitmproxy-ca-cert.pem')
bundle = cert_dir / 'ca-bundle.crt'
parts = []
for p in mitm:
    parts.append(pathlib.Path(p).read_text(encoding='utf-8').strip())
bundle.write_text('\n'.join(parts) + '\n', encoding='utf-8')
print('Wrote', bundle)
"@
    $bundle = Join-Path $CertDir "ca-bundle.crt"
    $env:SSL_CERT_FILE = $bundle
    $env:REQUESTS_CA_BUNDLE = $bundle
    Write-Host "OK: venv CA bundle -> $bundle" -ForegroundColor Green
}

Write-Host "Installing CA to current-user Trusted Root (no admin)..." -ForegroundColor Yellow
certutil -user -addstore Root $CertCer 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "WARN: certutil failed. Double-click to install manually: $CertCer" -ForegroundColor Yellow
} else {
    Write-Host "OK: mitmproxy CA trusted for current Windows user." -ForegroundColor Green
}
Write-Host ""
Write-Host "Headed Chrome shows a padlock when MITMPROXY_CA_CERT is trusted (not bypass flags)." -ForegroundColor Cyan
Write-Host "1. Restart orchestrator: .\scripts\run-orchestrator-local.ps1" -ForegroundColor Cyan
Write-Host "2. Close ALL Chrome/Chromium windows, then rerun the Kia pipeline." -ForegroundColor Cyan
Write-Host "   Re-run this script after every egress-proxy container recreate (CA rotates)." -ForegroundColor DarkGray
