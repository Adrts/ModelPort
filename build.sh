#!/usr/bin/env bash
# ============================================================
#  Build a self-contained ModelPort package for Linux x64.
#
#  The portable package contains:
#    - ModelPort + _internal/ : Tkinter desktop UI bundled by PyInstaller
#    - runtime/node           : bundled Node.js runtime (no Node install needed)
#    - src/ + package.json    : Node.js backend source files
#  The target PC needs neither Python nor Node.js.
#
#  Build machine requirements: Python 3.10+ with Tkinter, tar/xz, and
#  network access (or a local Node.js archive via --node-archive).
#  PyInstaller is installed into a local .venv/ virtualenv when
#  not already available.
#
#  Usage:
#    ./build-portable.sh [options]
#
#  Options:
#    --python PATH          Python 3.10+ (with Tkinter) used as build interpreter
#    --node-version VER     Node.js version to bundle (default: newest LTS)
#    --node-archive PATH    Local node-vX-linux-x64.tar.xz/.tar.gz to use offline
#    --name NAME            Output folder / archive name (default: ModelPort-portable-linux-x64)
#    --dist-dir DIR         Output directory (default: dist)
#    -h, --help             Show this help
# ============================================================
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
NAME="ModelPort-portable-linux-x64"
DIST_DIR="dist"
PYTHON_BIN="${PYTHON:-}"
NODE_VERSION=""
NODE_ARCHIVE=""

usage() {
    sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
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
        --node-version)
            [ "$#" -ge 2 ] || fail "--node-version requires a value"
            NODE_VERSION="${2#v}"; shift 2 ;;
        --node-archive)
            [ "$#" -ge 2 ] || fail "--node-archive requires a value"
            NODE_ARCHIVE="$2"; shift 2 ;;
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

download_to() {
    local url="$1" out="$2"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 3 "$url" -o "$out"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$out" "$url"
    else
        fail "curl or wget is required to download Node.js (or use --node-archive)."
    fi
}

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

# ---- 1. build the Tkinter desktop frontend ------------------------
echo "[build] Bundling desktop frontend with PyInstaller..."
pyi_dist="$tmp/pyi-dist"
pyi_work="$tmp/pyi-build"
pyi_spec="$tmp/pyi-spec"
mkdir -p "$pyi_dist" "$pyi_work" "$pyi_spec"

[ -f "$ROOT/src/frontend/icon.png" ] || fail "Missing required file: src/frontend/icon.png"

"$TOOL_PYTHON" -m PyInstaller --noconfirm --clean --windowed --name ModelPort \
    --distpath "$pyi_dist" --workpath "$pyi_work" --specpath "$pyi_spec" \
    --paths "$ROOT/src/frontend" \
    --add-data "$ROOT/src/frontend/icon.png:." \
    --hidden-import theme --hidden-import backend --hidden-import app \
    --hidden-import page_models --hidden-import page_review --hidden-import page_targets \
    --hidden-import palette --hidden-import dialogs --hidden-import util \
    "$ROOT/src/frontend/modelport.py" \
    || fail "PyInstaller failed to build the desktop frontend."

FRONTEND_BUILD="$pyi_dist/ModelPort"
[ -x "$FRONTEND_BUILD/ModelPort" ] || fail "PyInstaller output is missing the ModelPort executable."

# ---- 2. get node binary -------------------------------------------
mkdir -p "$tmp/extract"
if [ -n "$NODE_ARCHIVE" ]; then
    [ -f "$NODE_ARCHIVE" ] || fail "Node archive not found: $NODE_ARCHIVE"
    echo "[build] Using local Node.js archive: $NODE_ARCHIVE"
    archive="$NODE_ARCHIVE"
    ver="local"
else
    if [ -z "$NODE_VERSION" ]; then
        echo "[build] Looking up the newest Node.js LTS release..."
        index="$tmp/node-index.json"
        download_to "https://nodejs.org/dist/index.json" "$index" || fail "Could not download Node.js release index."
        NODE_VERSION=$("$PYTHON_BIN" -c 'import json, sys; data = json.load(open(sys.argv[1], encoding="utf-8")); print(next(item["version"].lstrip("v") for item in data if item.get("lts")))' "$index") \
            || fail "Could not determine the current Node.js LTS version."
    fi
    ver="$NODE_VERSION"
    archive="$tmp/node.tar.xz"
    url="https://nodejs.org/dist/v${ver}/node-v${ver}-linux-x64.tar.xz"
    echo "[build] Downloading Node.js v$ver (linux-x64)..."
    echo "        $url"
    download_to "$url" "$archive" || fail "Failed to download Node.js. Use --node-archive for an offline build."
fi

echo "[build] Extracting Node.js..."
case "$archive" in
    *.tar.xz|*.txz) tar -xJf "$archive" -C "$tmp/extract" ;;
    *.tar.gz|*.tgz) tar -xzf "$archive" -C "$tmp/extract" ;;
    *.tar) tar -xf "$archive" -C "$tmp/extract" ;;
    *) tar -xf "$archive" -C "$tmp/extract" ;;
esac

node_bin=$(find "$tmp/extract" -type f -path '*/bin/node' | head -n 1)
[ -n "$node_bin" ] || fail "bin/node not found inside the archive."
echo "[build] node: $node_bin ($(du -h "$node_bin" | cut -f1))"

# ---- 3. stage the app ---------------------------------------------
# Layout (ModelPort executable locates runtime/, src/ and package.json next to itself):
#   ModelPort
#   _internal/       (PyInstaller Python + Tcl/Tk runtime)
#   runtime/node
#   src/cli.mjs, src/server, src/core, src/resources
#   package.json, README.md, LICENSE
stage="$tmp/$NAME"
mkdir -p "$stage/src" "$stage/runtime"

cp -a "$FRONTEND_BUILD/." "$stage/"
chmod +x "$stage/ModelPort"

cp "$ROOT/src/cli.mjs" "$stage/src/cli.mjs"
for dir in server core resources; do
    [ -d "$ROOT/src/$dir" ] || fail "Missing required directory: src/$dir"
    cp -a "$ROOT/src/$dir" "$stage/src/$dir"
done
for file in package.json README.md LICENSE; do
    [ -f "$ROOT/$file" ] || fail "Missing required file: $file"
    cp "$ROOT/$file" "$stage/$file"
done

cp "$node_bin" "$stage/runtime/node"
chmod +x "$stage/runtime/node"
node_root=$(dirname "$(dirname "$node_bin")")
if [ -f "$node_root/LICENSE" ]; then
    cp "$node_root/LICENSE" "$stage/runtime/NODE-LICENSE.txt"
fi

# ---- 4. archive ---------------------------------------------------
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
echo "        The target PC needs neither Python nor Node.js."