# Build the Windows deliverables into release\: a portable ZIP (and the Inno Setup installer when Inno Setup 6 is
# installed), named after the ReefKit release convention read by ReefKit Launcher (packaging\reefkit_release.py):
# SeaV-vX.Y.Z-win64.zip, SeaV-vX.Y.Z-setup.exe and SHA256SUMS.txt. Nothing is published.
# The version comes from src\seav\__init__.py. Runs with the default RemoteSigned policy (no Bypass needed).
param(
    [string]$Python = "",
    # Git tag being released (vX.Y.Z): the build stops if it differs from the version of the code.
    [string]$Tag = "",
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $Python) { $Python = Join-Path $projectRoot '.venv\Scripts\python.exe' }
$dist = Join-Path $projectRoot 'dist'
$work = Join-Path $projectRoot 'build\pyinstaller'
$release = Join-Path $projectRoot 'release'
$bundle = Join-Path $dist 'SeaV'
$exeName = 'SeaV.exe'
# The self-test and the smoke test run on a throw-away workspace, never on Documents\SeaV.
$sandbox = Join-Path $env:TEMP "seav-build-$PID"

function Get-AppVersion {
    $source = Get-Content (Join-Path $projectRoot 'src\seav\__init__.py') -Raw
    if ($source -notmatch '__version__ = "(\d+\.\d+\.\d+)"') { throw '__version__ must be in the X.Y.Z form.' }
    return $Matches[1]
}

function Assert-BuildEnvironment {
    if (-not (Test-Path $Python)) { throw "Python not found: $Python (create .venv, see the README)." }
    & $Python -c "import struct, sys; sys.exit(sys.version_info < (3, 11) or struct.calcsize('P') != 8)"
    if ($LASTEXITCODE -ne 0) { throw 'A 64-bit Python 3.11 or later is required.' }
    & $Python -c "import PyInstaller, PIL, PySide6, seav"
    if ($LASTEXITCODE -ne 0) { throw 'Build dependencies are missing: python -m pip install -e ".[build]"' }
}

function Find-InnoSetup {
    $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($folder in @("$env:LOCALAPPDATA\Programs", ${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
        if (-not $folder) { continue }
        $candidate = Join-Path $folder 'Inno Setup 6\ISCC.exe'
        if (Test-Path $candidate) { return $candidate }
    }
    throw 'Inno Setup 6 is required (winget install JRSoftware.InnoSetup) or use -SkipInstaller.'
}

function Test-FrozenBuild([string]$Executable) {
    # Self-test with no Python on PATH and no PYTHON* variable, from an unrelated folder, on a temporary workspace.
    $report = Join-Path $sandbox 'selftest.txt'
    $savedPath = $env:PATH
    $savedHome = $env:SEAV_HOME
    $savedPython = Get-ChildItem Env: | Where-Object { $_.Name -like 'PYTHON*' }
    try {
        $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
        $env:SEAV_HOME = Join-Path $sandbox 'home'
        $savedPython | ForEach-Object { Remove-Item "Env:$($_.Name)" }
        $process = Start-Process -FilePath $Executable -ArgumentList '--self-test', "`"$report`"" `
            -WorkingDirectory $env:TEMP -Wait -PassThru
        if (Test-Path $report) { Get-Content $report -Encoding UTF8 | Write-Host }
        if ($process.ExitCode -ne 0) { throw "Self-test failed for $Executable." }
    } finally {
        $env:PATH = $savedPath
        $env:SEAV_HOME = $savedHome
        $savedPython | ForEach-Object { Set-Item "Env:$($_.Name)" $_.Value }
    }
}

function New-PortableArchive([string]$Destination) {
    # SeaV.exe sits at the root of the archive. Python writes standard '/' separators.
    Remove-Item $Destination -ErrorAction SilentlyContinue
    $archiveBase = $Destination -replace '\.zip$', ''
    & $Python -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" $archiveBase $bundle
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the portable archive.' }
    # Test the archive as a user gets it: extracted to a folder whose name has spaces and accents.
    $extracted = Join-Path $env:TEMP "SeaV vérif é $PID"
    Remove-Item $extracted -Recurse -Force -ErrorAction SilentlyContinue
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($Destination, $extracted)
        Test-FrozenBuild (Join-Path $extracted $exeName)
    } finally {
        Remove-Item $extracted -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Push-Location $projectRoot
try {
    $started = Get-Date
    $version = Get-AppVersion
    $baseName = "SeaV-v$version"
    Write-Host "SeaV $version"
    Assert-BuildEnvironment
    New-Item -ItemType Directory -Force $sandbox | Out-Null
    $tagArguments = if ($Tag) { @('--tag', $Tag) } else { @() }
    & $Python packaging\reefkit_release.py version @tagArguments
    if ($LASTEXITCODE -ne 0) { throw 'The version of the code does not match the tag.' }
    # Fail early, before the long PyInstaller step, when the installer cannot be built.
    if (-not $SkipInstaller) { $iscc = Find-InnoSetup }

    & $Python -m PyInstaller --noconfirm --clean --log-level WARN --distpath $dist --workpath $work packaging\seav.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
    # Licence of the code, third-party notices and the texts of the bundled components (LGPL for Qt, Chromium credits...).
    Copy-Item LICENSE (Join-Path $bundle 'LICENSE.txt')
    Copy-Item THIRD_PARTY_NOTICES.md (Join-Path $bundle 'THIRD_PARTY_NOTICES.md')
    & $Python packaging\collect_licenses.py (Join-Path $bundle 'licenses')
    if ($LASTEXITCODE -ne 0) { throw 'Could not collect the licence texts.' }
    Test-FrozenBuild (Join-Path $bundle $exeName)

    New-Item -ItemType Directory -Force $release | Out-Null
    # SHA256SUMS.txt must never describe a stale installer: start from no deliverable of this version.
    foreach ($name in @("$baseName-win64.zip", "$baseName-setup.exe", 'SHA256SUMS.txt', 'release-notes.md')) {
        Remove-Item (Join-Path $release $name) -ErrorAction SilentlyContinue
    }
    New-PortableArchive (Join-Path $release "$baseName-win64.zip")

    if (-not $SkipInstaller) {
        $setup = Join-Path $release "$baseName-setup.exe"
        $icon = Join-Path $work 'seav\seav.ico'
        & $iscc /Q "/DAppVersion=$version" "/DOutputBaseName=$baseName-setup" "/DSourceDir=$bundle" `
            "/DOutputDir=$release" "/DIconFile=$icon" packaging\seav.iss
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $setup)) { throw 'Inno Setup compilation failed.' }
    }

    # Check the archive layout, then write SHA256SUMS.txt and release-notes.md.
    $finalizeArguments = @('--dir', $release) + $tagArguments
    if ($SkipInstaller) { $finalizeArguments += '--allow-missing-installer' }
    & $Python packaging\reefkit_release.py finalize @finalizeArguments
    if ($LASTEXITCODE -ne 0) { throw 'The deliverables do not follow the release convention.' }
    # Self-test from the extracted archive, as the Launcher gets it, in a sandboxed profile and workspace.
    & $Python packaging\reefkit_release.py smoke --dir $release --seconds 120 "--env=SEAV_HOME=$(Join-Path $sandbox 'smoke-home')" '--arg=--self-test' '--arg={report}'
    if ($LASTEXITCODE -ne 0) { throw 'SeaV.exe --self-test failed from the portable archive.' }

    Get-ChildItem $release -Filter "$baseName-*" | Where-Object { $_.Name -cmatch '-(win64\.zip|setup\.exe)$' } | ForEach-Object {
        Write-Host ('{0}  {1:N1} Mo' -f $_.Name, ($_.Length / 1MB))
    }
    $folderSize = (Get-ChildItem $bundle -Recurse -File | Measure-Object Length -Sum).Sum
    Write-Host ('Dossier SeaV : {0:N0} Mo' -f ($folderSize / 1MB))
    Write-Host ('Durée : {0:N0} s' -f ((Get-Date) - $started).TotalSeconds)
    Write-Host "Deliverables written to $release (nothing is published)"
} finally {
    Remove-Item $sandbox -Recurse -Force -ErrorAction SilentlyContinue
    Pop-Location
}
