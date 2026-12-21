param(
    [switch]$SkipWeb,
    [switch]$SkipApi
)

$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiPath = Join-Path $workspace "services\api"
$webPath = Join-Path $workspace "apps\web"
$venvPath = Join-Path $apiPath ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"

Write-Host "A-share Research - first-time setup" -ForegroundColor Cyan
Write-Host "Workspace: $workspace"

$freeBytes = (Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($workspace).Substring(0, 1))).Free
if ($freeBytes -lt 2GB) {
    throw "Less than 2 GB free. Clean up disk space before installing."
}

if (-not $SkipApi) {
    if (-not (Test-Path -LiteralPath $venvPython)) {
        python -m venv $venvPath
    }
    & $venvPython -m pip install --upgrade pip
    $apiRequirement = $apiPath + "[web,cn,research]"
    & $venvPython -m pip install -e $apiRequirement

    $apiEnv = Join-Path $apiPath ".env"
    if (-not (Test-Path -LiteralPath $apiEnv)) {
        Copy-Item -LiteralPath (Join-Path $apiPath ".env.example") -Destination $apiEnv
        Write-Host "Created services\api\.env. Fill in MySQL and AI settings." -ForegroundColor Yellow
    }
}

if (-not $SkipWeb) {
    Push-Location $webPath
    try {
        npm ci --no-audit --no-fund
    }
    finally {
        Pop-Location
    }

    $webEnv = Join-Path $webPath ".env.local"
    if (-not (Test-Path -LiteralPath $webEnv)) {
        "NEXT_PUBLIC_RESEARCH_API_URL=http://127.0.0.1:8420" | Set-Content -LiteralPath $webEnv -Encoding utf8
    }
}

Write-Host "Setup complete. Configure services\api\.env, then run start.bat." -ForegroundColor Green

