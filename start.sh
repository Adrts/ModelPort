#!/usr/bin/env sh
# ============================================================
#  ModelPort launcher (POSIX)
#  Keep in sync with start.cmd and start.ps1 - same flags,
#  same runtime lookup, same messages, same exit codes.
# ============================================================
set -u

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$DIR" || exit 1

port_text=3789
open=1
offline=0
show_help=0

usage() {
    echo ""
    echo "ModelPort launcher"
    echo ""
    echo "Usage:"
    echo "  start.sh [options]"
    echo ""
    echo "Options:"
    echo "  --port <n>    Port to listen on (default 3789, auto-scans forward if busy)"
    echo "  --open        Open the browser after startup (default)"
    echo "  --no-open     Start without opening the browser"
    echo "  --offline     Skip online requests"
    echo "  -h, --help    Show this help"
    echo ""
}

fail() {
    echo ""
    for line in "$@"; do echo "$line"; done
    if [ -t 0 ]; then
        printf "Press any key to continue . . ."
        read -r _ || true
        echo ""
    fi
    exit 1
}

# ---------- parse arguments ----------
while [ "$#" -gt 0 ]; do
    case "$1" in
        --port)
            if [ "$#" -lt 2 ]; then
                port_text=""
                break
            fi
            port_text=$2
            shift 2
            ;;
        --open)    open=1; shift ;;
        --no-open) open=0; shift ;;
        --offline) offline=1; shift ;;
        -h|--help) show_help=1; shift ;;
        *)
            echo "[ModelPort] Ignoring unknown argument: $1"
            shift
            ;;
    esac
done

# ---------- validate port ----------
if [ "$show_help" -eq 1 ]; then
    usage
    exit 0
fi

case "$port_text" in
    ''|*[!0-9]*)
        fail "[ModelPort] --port needs a number between 1 and 65535."
        ;;
esac
if [ "$port_text" -lt 1 ] || [ "$port_text" -gt 65535 ]; then
    fail "[ModelPort] --port needs a number between 1 and 65535."
fi

# ---------- locate a Node.js runtime ----------
node_exe=
if [ -x "$DIR/runtime/node" ]; then
    node_exe="$DIR/runtime/node"
elif command -v node >/dev/null 2>&1; then
    node_exe=node
fi

if [ -z "$node_exe" ]; then
    fail \
        "[ModelPort] Node.js runtime not found." \
        "            Install Node.js 20 or newer: https://nodejs.org/" \
        "            Then run start.sh again."
fi

# ---------- require Node.js 20+ ----------
node_full=$("$node_exe" -p process.versions.node 2>/dev/null)
if [ -z "$node_full" ]; then
    fail \
        "[ModelPort] Cannot execute $node_exe" \
        "            The Node.js installation looks incomplete."
fi

node_major=${node_full%%.*}
case "$node_major" in
    *[!0-9]*|"") node_major=0 ;;
esac
if [ "$node_major" -lt 20 ]; then
    fail \
        "[ModelPort] Found Node.js v$node_full, which is too old." \
        "            Node.js 20 or newer is required: https://nodejs.org/"
fi

# ---------- run ----------
set -- src/cli.mjs --port "$port_text"
if [ "$open" -eq 1 ]; then set -- "$@" --open; fi
if [ "$offline" -eq 1 ]; then set -- "$@" --offline; fi

echo ""
echo "[ModelPort] Node.js v$node_full"
echo "[ModelPort] Starting up. Press Ctrl+C to stop."
echo ""

"$node_exe" "$@"
code=$?

# 128+signal means the process was terminated by a signal (Ctrl+C)
if [ "$code" -eq 0 ] || [ "$code" -ge 128 ]; then
    echo ""
    echo "[ModelPort] Stopped."
    exit 0
fi

echo ""
echo "[ModelPort] Exited with code $code."
if [ -t 0 ]; then
    printf "Press any key to continue . . ."
    read -r _ || true
    echo ""
fi
exit 1