#!/usr/bin/env sh
set -u
cd "$(dirname "$0")" || exit 1
for py in python3 python; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import tkinter, sys; assert sys.version_info >= (3, 10)' >/dev/null 2>&1; then
        exec "$py" -m modelport
    fi
done
echo "[ModelPort] Python 3 with Tkinter was not found. Install Python 3.10+ from https://www.python.org/" >&2
exit 1
