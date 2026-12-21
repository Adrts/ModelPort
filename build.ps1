# 打包 Windows x64 便携版到 dist\ModelPort-portable-win-x64.zip
# 需要：Python 3.10+（带 Tkinter）和 PyInstaller（pip install pyinstaller）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root

$name = "ModelPort-portable-win-x64"
$candidates = @()
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $venvPy) { $candidates += $venvPy }
$candidates += @("python3", "python")
$python = $null
foreach ($cand in $candidates) {
    try {
        & $cand -c "import PyInstaller, tkinter, sys; assert sys.version_info >= (3, 10)" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $cand; break }
    }
    catch { }
}
if (-not $python) {
    throw "需要 Python 3.10+（带 Tkinter）和 PyInstaller，请先运行: pip install pyinstaller"
}

$tmp = Join-Path $root ".tmp\build"
$stage = Join-Path $tmp $name
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $stage, (Join-Path $tmp "spec") | Out-Null

$addData = "$root\modelport\resources;modelport\resources"
& $python -m PyInstaller --noconfirm --clean --windowed --name ModelPort `
    --distpath $tmp --workpath (Join-Path $tmp "work") --specpath (Join-Path $tmp "spec") `
    --paths $root --add-data $addData --collect-submodules modelport `
    (Join-Path $root "modelport\__main__.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败" }

Copy-Item -Path (Join-Path $tmp "ModelPort\*") -Destination $stage -Recurse -Force
Copy-Item -Path (Join-Path $root "README.md"), (Join-Path $root "LICENSE") -Destination $stage -Force

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$zip = Join-Path $dist "$name.zip"
Remove-Item -Force $zip -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $stage, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $false
)
Remove-Item -Recurse -Force $tmp
Write-Host "Built $zip"
