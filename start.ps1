param(
    [switch]$NoBrowser,
    [switch]$ResearchV2 = $true,
    [switch]$HistoryPersistence = $true,
    [switch]$MarketAnalysis = $true
)

$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiPath = Join-Path $workspace "services\api"
$webPath = Join-Path $workspace "apps\web"
$runPath = Join-Path $workspace ".run"
$venvPython = Join-Path $apiPath ".venv\Scripts\python.exe"
$apiEnv = Join-Path $apiPath ".env"

if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "Backend environment is missing. Run setup.ps1 first."
}
if (-not (Test-Path -LiteralPath (Join-Path $webPath "node_modules"))) {
    throw "Frontend dependencies are missing. Run setup.ps1 first."
}
if (-not (Test-Path -LiteralPath $apiEnv)) {
    throw "services\api\.env is missing. Copy .env.example and fill in MySQL settings."
}

Get-Content -LiteralPath $apiEnv | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
        return
    }
    $parts = $line.Split("=", 2)
    [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1], "Process")
}

New-Item -ItemType Directory -Path $runPath -Force | Out-Null

if ($ResearchV2 -or $HistoryPersistence -or $MarketAnalysis) {
    [Environment]::SetEnvironmentVariable("RESEARCH_V2_ENABLED", "true", "Process")
}
if ($HistoryPersistence) {
    [Environment]::SetEnvironmentVariable("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "true", "Process")
}
if ($MarketAnalysis) {
    [Environment]::SetEnvironmentVariable("RESEARCH_ANALYSIS_ENABLED", "true", "Process")
}

$apiProcess = Start-Process -FilePath $venvPython `
    -ArgumentList @("-m", "uvicorn", "quantagent.web.server:app", "--host", "127.0.0.1", "--port", "8420") `
    -WorkingDirectory $apiPath -WindowStyle Hidden -PassThru

$webProcess = Start-Process -FilePath "npm.cmd" `
    -ArgumentList @("run", "dev") `
    -WorkingDirectory $webPath -WindowStyle Hidden -PassThru

$apiProcess.Id | Set-Content -LiteralPath (Join-Path $runPath "api.pid") -Encoding ascii
$webProcess.Id | Set-Content -LiteralPath (Join-Path $runPath "web.pid") -Encoding ascii

Write-Host "API: http://127.0.0.1:8420" -ForegroundColor DarkGray
Write-Host "Web: http://127.0.0.1:3000/research" -ForegroundColor Cyan
Write-Host "Run stop.bat to stop both services."

if (-not $NoBrowser) {
    Start-Sleep -Seconds 3
    Start-Process "http://127.0.0.1:3000/research"
}

