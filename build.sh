#!/usr/bin/env bash
# 打包 Linux x64 便携版到 dist/ModelPort-portable-linux-x64.tar.gz
# 需要：Python 3.10+（带 Tkinter）和 PyInstaller（pip install pyinstaller）
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

NAME="ModelPort-portable-linux-x64"
PYTHON_BIN=""
for cand in "$ROOT/.venv/bin/python" python3 python; do
    if [ -x "$cand" ] || command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c 'import PyInstaller, tkinter, sys; assert sys.version_info >= (3, 10)' >/dev/null 2>&1; then
            PYTHON_BIN="$cand"
            break
        fi
    fi
done
if [ -z "$PYTHON_BIN" ]; then
    echo "需要 Python 3.10+（带 Tkinter）和 PyInstaller，请先运行: pip install pyinstaller" >&2
    exit 1
fi

TMP="$ROOT/.tmp/build"
STAGE="$TMP/$NAME"
rm -rf "$TMP"
mkdir -p "$STAGE" "$TMP/spec"
"$PYTHON_BIN" -m PyInstaller --noconfirm --clean --windowed --name ModelPort \
    --distpath "$TMP" --workpath "$TMP/work" --specpath "$TMP/spec" \
    --paths "$ROOT" \
    --add-data "$ROOT/modelport/resources:modelport/resources" \
    --collect-submodules modelport \
    "$ROOT/modelport/__main__.py" || { echo "PyInstaller 构建失败" >&2; exit 1; }
cp -a "$TMP/ModelPort/." "$STAGE/"
cp "$ROOT/README.md" "$ROOT/LICENSE" "$STAGE/"
mkdir -p "$ROOT/dist"
tar -czf "$ROOT/dist/$NAME.tar.gz" -C "$STAGE" .
rm -rf "$TMP"
echo "Built $ROOT/dist/$NAME.tar.gz"
