$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$runPath = Join-Path $workspace ".run"

foreach ($name in @("api", "web")) {
    $pidPath = Join-Path $runPath "$name.pid"
    if (-not (Test-Path -LiteralPath $pidPath)) {
        continue
    }
    $processId = [int](Get-Content -LiteralPath $pidPath -Raw)
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($process) {
        & taskkill.exe /PID $processId /T /F | Out-Host
        Write-Host "Stopped $name service (PID $processId)"
    }
    Remove-Item -LiteralPath $pidPath -Force
}

