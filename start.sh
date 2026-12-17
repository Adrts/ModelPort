#!/usr/bin/env sh
# ============================================================
#  ModelPort launcher (POSIX) — native desktop application
#  Keep in sync with start.cmd and start.ps1.
# ============================================================
set -u

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$DIR" || exit 1

show_help=0

usage() {
    echo ""
    echo "ModelPort desktop launcher"
    echo ""
    echo "Usage:"
    echo "  ./start.sh [options]"
    echo ""
    echo "Options:"
    echo "  -h, --help    Show this help"
    echo ""
    echo "ModelPort opens as a native desktop application (no web browser needed)."
    echo ""
}

fail() {
    echo ""
    for line in "$@"; do echo "$line"; done
    exit 1
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        -h|--help) show_help=1; shift ;;
        *) shift ;;
    esac
done

if [ "$show_help" -eq 1 ]; then
    usage
    exit 0
fi

python_exe=
if [ -x "$DIR/runtime/python3" ]; then
    python_exe="$DIR/runtime/python3"
elif command -v python3 >/dev/null 2>&1; then
    python_exe=python3
elif command -v python >/dev/null 2>&1; then
    python_exe=python
fi
if [ -z "$python_exe" ]; then
    fail \
        "[ModelPort] Python 3 with Tkinter was not found." \
        "            Install Python 3.10 or newer and try start.sh again."
fi

nohup "$python_exe" "$DIR/src/frontend/modelport.py" >/dev/null 2>&1 </dev/null &
disown 2>/dev/null || true
exit 0
