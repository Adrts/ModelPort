#requires -Version 5.1
<#
.SYNOPSIS
  Build a self-contained ModelPort package for Windows x64.

.DESCRIPTION
  ModelPort is a pure Python application with zero third-party runtime
  dependencies. The portable package contains:
    - ModelPort.exe + _internal/  : Tkinter desktop UI and Python backend bundled by PyInstaller
    - src\resources\              : JSON schema resource file
    - README.md, LICENSE
  The target PC needs neither Python nor any other runtime.

  Build machine requirements: Python 3.10+ with Tkinter and network access
  (PyInstaller is installed into a local .venv\ build virtualenv when not
  already available).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File build.ps1 -Python C:\Python312\python.exe
#>
[CmdletBinding()]
param(
    # Python 3.10+ (with Tkinter) used as the build interpreter. Empty = auto-detect.
    [string]$Python = "",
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

try {
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null

    # ---- 0. build tooling (PyInstaller) ---------------------------------
    $basePython = Resolve-BuildPython
    $toolPython = Resolve-ToolPython $basePython

    # ---- 1. build the Tkinter desktop UI + Python backend ----------------
    #     PyInstaller reads data files relative to the source, but imports the
    #     flat frontend modules through --paths. The pure Python backend lives
    #     under src\core and src\server and is collected as submodules.
    $pyiDist = Join-Path $tmp "pyi-dist"
    $pyiWork = Join-Path $tmp "pyi-build"
    $pyiSpec = Join-Path $tmp "pyi-spec"
    New-Item -ItemType Directory -Force -Path $pyiDist, $pyiWork, $pyiSpec | Out-Null

    Write-Host "[build] Bundling desktop app with PyInstaller..." -ForegroundColor Cyan
    $frontendDir = Join-Path $root "src\frontend"
    $srcDir = Join-Path $root "src"
    $iconPath = Join-Path $frontendDir "icon.png"
    if (-not (Test-Path -LiteralPath $iconPath)) { throw "Missing required file: src\frontend\icon.png" }

    & $toolPython -m PyInstaller --noconfirm --clean --windowed --name ModelPort `
        --distpath $pyiDist --workpath $pyiWork --specpath $pyiSpec `
        --paths $frontendDir --paths $srcDir `
        --add-data "$iconPath;." `
        --hidden-import theme --hidden-import backend --hidden-import app `
        --hidden-import page_models --hidden-import page_review --hidden-import page_targets `
        --hidden-import dialogs --hidden-import util `
        --collect-submodules core --collect-submodules server `
        (Join-Path $frontendDir "modelport.py")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed to build the desktop app." }

    $frontendBuild = Join-Path $pyiDist "ModelPort"
    $frontendExe = Join-Path $frontendBuild "ModelPort.exe"
    if (-not (Test-Path -LiteralPath $frontendExe)) { throw "PyInstaller output is missing ModelPort.exe." }

    # ---- 2. stage the app ------------------------------------------------
    # Layout (ModelPort.exe locates src\resources next to itself):
    #   ModelPort.exe
    #   _internal/          (PyInstaller Python + Tcl/Tk runtime + core/server modules)
    #   src\resources\modelport.schema.json
    #   README.md, LICENSE
    $stage = Join-Path $tmp $Name
    New-Item -ItemType Directory -Force -Path $stage | Out-Null

    Copy-Item -Path (Join-Path $frontendBuild "*") -Destination $stage -Recurse -Force

    $stageSrc = Join-Path $stage "src"
    $stageResources = Join-Path $stageSrc "resources"
    New-Item -ItemType Directory -Force -Path $stageResources | Out-Null
    $resourcesDir = Join-Path $srcDir "resources"
    if (-not (Test-Path -LiteralPath $resourcesDir)) { throw "Missing required directory: src\resources" }
    Copy-Item -Path (Join-Path $resourcesDir "*") -Destination $stageResources -Recurse -Force
    foreach ($file in @("README.md", "LICENSE")) {
        $srcFile = Join-Path $root $file
        if (-not (Test-Path -LiteralPath $srcFile)) { throw "Missing required file: $file" }
        Copy-Item -Path $srcFile -Destination (Join-Path $stage $file) -Force
    }

    # ---- 3. zip ----------------------------------------------------------
    $outDir = Join-Path $root $DistDir
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    $zipOut = Join-Path $outDir "$Name.zip"
    if (Test-Path -LiteralPath $zipOut) { Remove-Item -Force -LiteralPath $zipOut }

    Write-Host "[build] Compressing..." -ForegroundColor Cyan
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            if (Test-Path -LiteralPath $zipOut) { Remove-Item -Force -LiteralPath $zipOut }
            [System.IO.Compression.ZipFile]::CreateFromDirectory(
                $stage,
                $zipOut,
                [System.IO.Compression.CompressionLevel]::Optimal,
                $false
            )
            break
        }
        catch {
            if ($attempt -eq 3) { throw }
            Write-Host "[build] Compression failed (attempt $attempt), retrying..." -ForegroundColor Yellow
            Start-Sleep -Milliseconds 800
        }
    }

    $info = Get-Item -LiteralPath $zipOut
    Write-Host ""
    Write-Host "[build] Done." -ForegroundColor Green
    Write-Host ("        {0}  ({1:N1} MB)" -f $info.FullName, ($info.Length / 1MB))
    Write-Host "        Unzip anywhere, then double-click ModelPort.exe."
    Write-Host "        The target PC needs neither Python nor any other runtime."
}
catch {
    Write-Host ""
    Write-Host "[build] Failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -Recurse -Force -LiteralPath $tmp -ErrorAction SilentlyContinue }
}
