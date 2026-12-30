# Static checks, formatting, types and tests (offscreen Qt: no window appears).
# PDF tests (marker "slow") print real PDFs with Qt WebEngine (nothing to install); skip them with -SkipSlow.
param([string]$Python = "", [switch]$SkipSlow)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $Python) { $Python = Join-Path $projectRoot '.venv\Scripts\python.exe' }
$previousPlatform = $env:QT_QPA_PLATFORM
$previousHome = $env:SEAV_HOME
Push-Location $projectRoot
try {
    $env:QT_QPA_PLATFORM = 'offscreen'
    # Never let a test read or write the real Documents\SeaV folder.
    $env:SEAV_HOME = Join-Path $env:TEMP "seav-check-$PID"
    & $Python -m ruff check .
    if ($LASTEXITCODE -ne 0) { throw 'Static checks failed.' }
    & $Python -m ruff format --check .
    if ($LASTEXITCODE -ne 0) { throw 'Formatting check failed.' }
    & $Python -m mypy
    if ($LASTEXITCODE -ne 0) { throw 'Type checks failed.' }
    $pytestArgs = @('-q')
    if ($SkipSlow) { $pytestArgs += @('-m', 'not slow') }
    & $Python -m pytest @pytestArgs
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
} finally {
    Pop-Location
    Remove-Item (Join-Path $env:TEMP "seav-check-$PID") -Recurse -ErrorAction SilentlyContinue
    $env:QT_QPA_PLATFORM = $previousPlatform
    $env:SEAV_HOME = $previousHome
}
