#requires -Version 5.1
<#
.SYNOPSIS
  Build a self-contained ModelPort package for Windows x64.

.DESCRIPTION
  ModelPort has zero npm/pip runtime dependencies. The portable package contains:
    - ModelPort.exe + _internal/  : Tkinter desktop UI bundled by PyInstaller
    - runtime\node.exe            : bundled Node.js runtime (no Node install needed)
    - src/ + package.json         : Node.js backend source files
  The target PC needs neither Python nor Node.js.

  Build machine requirements: Python 3.10+ with Tkinter, and network access
  (or a local Node.js zip via -NodeZip). PyInstaller is installed into a local
  .venv\ build virtualenv when not already available.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1 -NodeVersion 24.11.0

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1 -NodeZip C:\path\node.zip

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build-portable.ps1 -Python C:\Python312\python.exe
#>
[CmdletBinding()]
param(
    # Python 3.10+ (with Tkinter) used as the build interpreter. Empty = auto-detect.
    [string]$Python = "",
    # Node.js version to bundle, e.g. 24.11.0. Empty = newest LTS.
    [string]$NodeVersion = "",
    # Local node-vX-win-x64.zip to use instead of downloading.
    [string]$NodeZip = "",
    # Output folder / zip name.
    [string]$Name = "ModelPort-portable-win-x64",
    [string]$DistDir = "dist"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("modelport-build-" + [guid]::NewGuid().ToString("N").Substring(0, 8))

function Resolve-BuildPython {
    $candidates = @()
    if ($Python) { $candidates += $Python }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { $candidates += $cmd.Source }
    }
    foreach ($candidate in $candidates) {
        try {
            $ver = & $candidate -c "import sys, tkinter; assert sys.version_info >= (3, 10); print(sys.version.split()[0])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver) {
                Write-Host "[build] Using Python $ver ($candidate)" -ForegroundColor Cyan
                return $candidate
            }
        }
        catch { }
    }
    throw "Python 3.10+ with Tkinter was not found. Install it or pass -Python C:\path\to\python.exe."
}

function Resolve-ToolPython([string]$basePython) {
    $venvDir = Join-Path $root ".venv"
    $venvPy = Join-Path $venvDir "Scripts\python.exe"

    if (Test-Path -LiteralPath $venvPy) {
        try {
            & $venvPy -c "import PyInstaller, tkinter" 2>$null
            if ($LASTEXITCODE -eq 0) { return $venvPy }
        }
        catch { }
    }
    try {
        & $basePython -c "import PyInstaller, tkinter" 2>$null
        if ($LASTEXITCODE -eq 0) { return $basePython }
    }
    catch { }

    if (-not (Test-Path -LiteralPath $venvPy)) {
        Write-Host "[build] Creating build virtualenv: $venvDir" -ForegroundColor Cyan
        & $basePython -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw "Failed to create the build virtualenv." }
    }
    Write-Host "[build] Installing PyInstaller into build virtualenv..." -ForegroundColor Cyan
    & $venvPy -m pip install --disable-pip-version-check --quiet "pyinstaller>=6.10"
    if ($LASTEXITCODE -ne 0) { throw "Failed to install PyInstaller. Run 'pip install pyinstaller' manually and retry." }
    & $venvPy -c "import PyInstaller, tkinter" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller or Tkinter is not available in $venvPy." }
    return $venvPy
}

function Resolve-NodeVersion {
    if ($NodeVersion) { return $NodeVersion.TrimStart("v") }
    Write-Host "[build] Looking up the newest Node.js LTS release..." -ForegroundColor Cyan
    $index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json" -UseBasicParsing
    $entry = $index | Where-Object { $_.lts } | Select-Object -First 1
    if (-not $entry) { throw "Could not determine the current Node.js LTS version." }
    return $entry.version.TrimStart("v")
}

function Get-NodeLicense([System.IO.DirectoryInfo]$nodeDir) {
    $license = Join-Path $nodeDir.FullName "LICENSE"
    if (Test-Path -LiteralPath $license) { return $license }
    return $null
}

try {
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null

    # ---- 0. build tooling (PyInstaller) ---------------------------------
    $basePython = Resolve-BuildPython
    $toolPython = Resolve-ToolPython $basePython

    # ---- 1. build the Tkinter desktop frontend ---------------------------
    #     PyInstaller reads data files relative to the source, but imports the
    #     flat frontend modules through --paths.
    $pyiDist = Join-Path $tmp "pyi-dist"
    $pyiWork = Join-Path $tmp "pyi-build"
    $pyiSpec = Join-Path $tmp "pyi-spec"
    New-Item -ItemType Directory -Force -Path $pyiDist, $pyiWork, $pyiSpec | Out-Null

    Write-Host "[build] Bundling desktop frontend with PyInstaller..." -ForegroundColor Cyan
    $frontendDir = Join-Path $root "src\frontend"
    $iconPath = Join-Path $frontendDir "icon.png"
    if (-not (Test-Path -LiteralPath $iconPath)) { throw "Missing required file: src\frontend\icon.png" }

    & $toolPython -m PyInstaller --noconfirm --clean --windowed --name ModelPort `
        --distpath $pyiDist --workpath $pyiWork --specpath $pyiSpec `
        --paths $frontendDir `
        --add-data "$iconPath;." `
        --hidden-import theme --hidden-import backend --hidden-import app `
        --hidden-import page_models --hidden-import page_review --hidden-import page_targets `
        --hidden-import palette --hidden-import dialogs --hidden-import util `
        (Join-Path $frontendDir "modelport.py")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed to build the desktop frontend." }

    $frontendBuild = Join-Path $pyiDist "ModelPort"
    $frontendExe = Join-Path $frontendBuild "ModelPort.exe"
    if (-not (Test-Path -LiteralPath $frontendExe)) { throw "PyInstaller output is missing ModelPort.exe." }

    # ---- 2. get node.exe -------------------------------------------------
    $extract = Join-Path $tmp "extract"
    if ($NodeZip) {
        if (-not (Test-Path $NodeZip)) { throw "Node zip not found: $NodeZip" }
        Write-Host "[build] Using local Node.js archive: $NodeZip" -ForegroundColor Cyan
        $zip = $NodeZip
        $ver = "local"
    }
    else {
        $ver = Resolve-NodeVersion
        $zip = Join-Path $tmp "node.zip"
        $url = "https://nodejs.org/dist/v$ver/node-v$ver-win-x64.zip"
        Write-Host "[build] Downloading Node.js v$ver (win-x64)..." -ForegroundColor Cyan
        Write-Host "        $url"
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    }

    Write-Host "[build] Extracting Node.js..." -ForegroundColor Cyan
    Expand-Archive -Path $zip -DestinationPath $extract -Force

    $nodeExe = Get-ChildItem -Path $extract -Recurse -Filter "node.exe" -File | Select-Object -First 1
    if (-not $nodeExe) { throw "node.exe not found inside the archive." }
    Write-Host ("[build] node.exe: {0} ({1:N1} MB)" -f $nodeExe.FullName, ($nodeExe.Length / 1MB))

    # ---- 3. stage the app ------------------------------------------------
    # Layout (ModelPort.exe locates runtime/, src/ and package.json next to itself):
    #   ModelPort.exe
    #   _internal/       (PyInstaller Python + Tcl/Tk runtime)
    #   runtime/node.exe
    #   src/cli.mjs, src/server, src/core, src/resources
    #   package.json, README.md, LICENSE
    $stage = Join-Path $tmp $Name
    New-Item -ItemType Directory -Force -Path $stage | Out-Null

    Copy-Item -Path (Join-Path $frontendBuild "*") -Destination $stage -Recurse -Force

    $stageSrc = Join-Path $stage "src"
    New-Item -ItemType Directory -Force -Path $stageSrc | Out-Null
    $backendFiles = @("cli.mjs")
    foreach ($file in $backendFiles) {
        $srcFile = Join-Path $root "src\$file"
        if (-not (Test-Path -LiteralPath $srcFile)) { throw "Missing required file: src\$file" }
        Copy-Item -Path $srcFile -Destination (Join-Path $stageSrc $file) -Force
    }
    foreach ($dir in @("server", "core", "resources")) {
        $srcDir = Join-Path $root "src\$dir"
        if (-not (Test-Path -LiteralPath $srcDir)) { throw "Missing required directory: src\$dir" }
        Copy-Item -Path $srcDir -Destination (Join-Path $stageSrc $dir) -Recurse -Force
    }
    foreach ($file in @("package.json", "README.md", "LICENSE")) {
        $srcFile = Join-Path $root $file
        if (-not (Test-Path -LiteralPath $srcFile)) { throw "Missing required file: $file" }
        Copy-Item -Path $srcFile -Destination (Join-Path $stage $file) -Force
    }

    $runtimeDir = Join-Path $stage "runtime"
    New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
    Copy-Item -Path $nodeExe.FullName -Destination (Join-Path $runtimeDir "node.exe") -Force
    $nodeLicense = Get-NodeLicense $nodeExe.Directory
    if ($nodeLicense) {
        Copy-Item -Path $nodeLicense -Destination (Join-Path $runtimeDir "NODE-LICENSE.txt") -Force
    }

    # ---- 4. zip ----------------------------------------------------------
    $outDir = Join-Path $root $DistDir
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    $zipOut = Join-Path $outDir "$Name.zip"
    if (Test-Path -LiteralPath $zipOut) { Remove-Item -Force -LiteralPath $zipOut }

    Write-Host "[build] Compressing..." -ForegroundColor Cyan
    Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zipOut

    $info = Get-Item -LiteralPath $zipOut
    Write-Host ""
    Write-Host "[build] Done." -ForegroundColor Green
    Write-Host ("        {0}  ({1:N1} MB)" -f $info.FullName, ($info.Length / 1MB))
    Write-Host "        Unzip anywhere, then double-click ModelPort.exe."
    Write-Host "        The target PC needs neither Python nor Node.js."
}
catch {
    Write-Host ""
    Write-Host "[build] Failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -Recurse -Force -LiteralPath $tmp -ErrorAction SilentlyContinue }
}