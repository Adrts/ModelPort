#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if ! command -v node >/dev/null 2>&1; then
  echo "[ModelPort] 未找到 Node.js，请先安装 Node.js 20+：https://nodejs.org/"
  exit 1
fi
exec node bin/modelport.mjs --open "$@"
