param(
  [int]$Port = 3789
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Host "[ModelPort] 未找到 Node.js，请先安装 Node.js 20+：https://nodejs.org/" -ForegroundColor Red
  exit 1
}
node bin/modelport.mjs --open --port $Port
