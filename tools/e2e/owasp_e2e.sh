#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
product="${1:-$root}"
if [ "$#" -gt 0 ]; then shift; fi
python="${PYTHON:-$root/service/.venv/bin/python}"
if [ ! -x "$python" ] && [ -x "$root/service/.venv/Scripts/python.exe" ]; then
    python="$root/service/.venv/Scripts/python.exe"
fi
exec "$python" "$root/tools/e2e/owasp_e2e.py" "$product" "$@"
