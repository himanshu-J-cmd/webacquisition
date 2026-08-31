param(
    [switch]$SkipDocker,
    [switch]$SkipInfra,
    [switch]$OptionalScans
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$evidenceDir = Join-Path $repoRoot "evidence\security\$timestamp"
New-Item -ItemType Directory -Force -Path $evidenceDir | Out-Null

function Invoke-EvidenceCommand {
    param(
        [string]$Name,
        [string]$Command,
        [string]$WorkingDirectory = $repoRoot
    )

    $logPath = Join-Path $evidenceDir "$Name.log"
    "## $Name" | Tee-Object -FilePath $logPath
    "Working directory: $WorkingDirectory" | Tee-Object -FilePath $logPath -Append
    "Command: $Command" | Tee-Object -FilePath $logPath -Append
    "" | Tee-Object -FilePath $logPath -Append

    Push-Location $WorkingDirectory
    try {
        powershell -NoProfile -Command $Command 2>&1 | Tee-Object -FilePath $logPath -Append
        if ($LASTEXITCODE -ne 0) {
            throw "$Name failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

Invoke-EvidenceCommand -Name "git-status" -Command "git status --short"
Invoke-EvidenceCommand -Name "git-diff-check" -Command "git diff --check"

if (-not $SkipDocker) {
    Invoke-EvidenceCommand `
        -Name "docker-compose-integration" `
        -Command "docker compose -f docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from test-runner"

    Invoke-EvidenceCommand `
        -Name "docker-compose-cleanup" `
        -Command "docker compose -f docker-compose.test.yml down"
}

if (-not $SkipInfra) {
    $infraDir = Join-Path $repoRoot "infra"
    if (-not (Test-Path (Join-Path $infraDir "node_modules"))) {
        Invoke-EvidenceCommand -Name "infra-npm-install" -Command "npm install --no-audit --progress=false" -WorkingDirectory $infraDir
    }
    Invoke-EvidenceCommand -Name "infra-build" -Command "npm run build" -WorkingDirectory $infraDir
    Invoke-EvidenceCommand -Name "infra-tests" -Command "npm test -- --runInBand" -WorkingDirectory $infraDir
}

if ($OptionalScans) {
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Invoke-EvidenceCommand -Name "npm-audit" -Command "npm audit --audit-level=high" -WorkingDirectory (Join-Path $repoRoot "infra")
    }

    if (Get-Command pip-audit -ErrorAction SilentlyContinue) {
        Invoke-EvidenceCommand -Name "pip-audit-orchestrator" -Command "pip-audit -r orchestrator\requirements.txt"
    }

    if (Get-Command trivy -ErrorAction SilentlyContinue) {
        Invoke-EvidenceCommand -Name "trivy-fs" -Command "trivy fs --severity HIGH,CRITICAL ."
    }

    if (Get-Command syft -ErrorAction SilentlyContinue) {
        Invoke-EvidenceCommand -Name "sbom-syft" -Command "syft . -o spdx-json=$evidenceDir\sbom.spdx.json"
    }
}

"Evidence written to $evidenceDir"
