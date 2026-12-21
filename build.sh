#!/usr/bin/env bash
# ============================================================
#  Build a self-contained ModelPort package for Linux x64.
#
#  ModelPort is a pure Python application with zero third-party runtime
#  dependencies. The portable package contains:
#    - ModelPort + _internal/ : Tkinter desktop UI and Python backend bundled by PyInstaller
#    - src/resources/         : JSON schema resource file
#    - README.md, LICENSE
#  The target PC needs neither Python nor any other runtime.
#
#  Build machine requirements: Python 3.10+ with Tkinter, tar/xz, and
#  network access (PyInstaller is installed into a local .venv/ virtualenv
#  when not already available).
#
#  Usage:
#    ./build.sh [options]
#
#  Options:
#    --python PATH          Python 3.10+ (with Tkinter) used as build interpreter
#    --name NAME            Output folder / archive name (default: ModelPort-portable-linux-x64)
#    --dist-dir DIR         Output directory (default: dist)
#    -h, --help             Show this help
# ============================================================
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
NAME="ModelPort-portable-linux-x64"
DIST_DIR="dist"
PYTHON_BIN="${PYTHON:-}"

usage() {
    sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'
}

fail() {
    echo "" >&2
    echo "[build] Failed: $*" >&2
    exit 1
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --python)
            [ "$#" -ge 2 ] || fail "--python requires a value"
            PYTHON_BIN="$2"; shift 2 ;;
        --name)
            [ "$#" -ge 2 ] || fail "--name requires a value"
            NAME="$2"; shift 2 ;;
        --dist-dir)
            [ "$#" -ge 2 ] || fail "--dist-dir requires a value"
            DIST_DIR="$2"; shift 2 ;;
        -h|--help)
            usage; exit 0 ;;
        *)
            fail "Unknown option: $1 (use --help)" ;;
    esac
done

case "$(uname -s)" in
    Linux) ;;
    *) fail "This script builds Linux packages; run it on Linux." ;;
esac
case "$(uname -m)" in
    x86_64|amd64) ;;
    *) fail "Only linux-x64 is supported by this script (found $(uname -m))." ;;
esac

if [ -z "$PYTHON_BIN" ]; then
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    done
fi
[ -n "$PYTHON_BIN" ] || fail "Python 3.10+ with Tkinter was not found. Install python3 + python3-tk, or pass --python PATH."
if ! "$PYTHON_BIN" -c 'import sys, tkinter; assert sys.version_info >= (3, 10)' >/dev/null 2>&1; then
    fail "Python 3.10+ with Tkinter is required (on Debian/Ubuntu: sudo apt install python3 python3-tk python3-venv)."
fi
echo "[build] Using Python: $PYTHON_BIN ($("$PYTHON_BIN" -c 'import sys; print(sys.version.split()[0])'))"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/modelport-build-XXXXXX")
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT

# ---- 0. build tooling (PyInstaller) -------------------------------
resolve_tool_python() {
    local venv_dir="$ROOT/.venv"
    local venv_py="$venv_dir/bin/python"

    if [ -x "$venv_py" ] && "$venv_py" -c 'import PyInstaller, tkinter' >/dev/null 2>&1; then
        TOOL_PYTHON="$venv_py"
        return
    fi
    if "$PYTHON_BIN" -c 'import PyInstaller, tkinter' >/dev/null 2>&1; then
        TOOL_PYTHON="$PYTHON_BIN"
        return
    fi
    if [ ! -x "$venv_py" ]; then
        echo "[build] Creating build virtualenv: $venv_dir"
        "$PYTHON_BIN" -m venv "$venv_dir" || fail "Failed to create build virtualenv. On Debian/Ubuntu install python3-venv."
    fi
    echo "[build] Installing PyInstaller into build virtualenv..."
    "$venv_py" -m pip install --disable-pip-version-check --quiet "pyinstaller>=6.10" \
        || fail "Failed to install PyInstaller. Install it manually (pip install pyinstaller) and retry."
    "$venv_py" -c 'import PyInstaller, tkinter' >/dev/null 2>&1 \
        || fail "PyInstaller or Tkinter is not available in $venv_py."
    TOOL_PYTHON="$venv_py"
}

resolve_tool_python
echo "[build] Using PyInstaller Python: $TOOL_PYTHON"

# ---- 1. build the Tkinter desktop UI + Python backend -------------
echo "[build] Bundling desktop app with PyInstaller..."
pyi_dist="$tmp/pyi-dist"
pyi_work="$tmp/pyi-build"
pyi_spec="$tmp/pyi-spec"
mkdir -p "$pyi_dist" "$pyi_work" "$pyi_spec"

[ -f "$ROOT/src/frontend/icon.png" ] || fail "Missing required file: src/frontend/icon.png"
[ -d "$ROOT/src/resources" ] || fail "Missing required directory: src/resources"

"$TOOL_PYTHON" -m PyInstaller --noconfirm --clean --windowed --name ModelPort \
    --distpath "$pyi_dist" --workpath "$pyi_work" --specpath "$pyi_spec" \
    --paths "$ROOT/src/frontend" --paths "$ROOT/src" \
    --add-data "$ROOT/src/frontend/icon.png:." \
    --hidden-import theme --hidden-import backend --hidden-import app \
    --hidden-import page_models --hidden-import page_review --hidden-import page_targets \
    --hidden-import dialogs --hidden-import util \
    --collect-submodules core --collect-submodules server \
    "$ROOT/src/frontend/modelport.py" \
    || fail "PyInstaller failed to build the desktop app."

FRONTEND_BUILD="$pyi_dist/ModelPort"
[ -x "$FRONTEND_BUILD/ModelPort" ] || fail "PyInstaller output is missing the ModelPort executable."

# ---- 2. stage the app ---------------------------------------------
# Layout (ModelPort executable locates src/resources next to itself):
#   ModelPort
#   _internal/       (PyInstaller Python + Tcl/Tk runtime + core/server modules)
#   src/resources/modelport.schema.json
#   README.md, LICENSE
stage="$tmp/$NAME"
mkdir -p "$stage/src/resources"

cp -a "$FRONTEND_BUILD/." "$stage/"
chmod +x "$stage/ModelPort"

cp -a "$ROOT/src/resources/." "$stage/src/resources/"
for file in README.md LICENSE; do
    [ -f "$ROOT/$file" ] || fail "Missing required file: $file"
    cp "$ROOT/$file" "$stage/$file"
done

# ---- 3. archive ---------------------------------------------------
case "$DIST_DIR" in
    /*) out_dir="$DIST_DIR" ;;
    *) out_dir="$ROOT/$DIST_DIR" ;;
esac
mkdir -p "$out_dir"
out_file="$out_dir/$NAME.tar.gz"
rm -f "$out_file"

echo "[build] Compressing..."
tar -czf "$out_file" -C "$stage" .

echo ""
echo "[build] Done."
echo "        $out_file  ($(du -h "$out_file" | cut -f1))"
echo "        Extract anywhere, then run ./ModelPort"
echo "        The target PC needs neither Python nor any other runtime."
