#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${BIZVOICE_PYTHON:-.venv/bin/python}"
if [[ ! -x "$python_bin" ]] && [[ "$python_bin" == ".venv/bin/python" ]]; then
  python_bin=python3
fi
exec "$python_bin" -m uvicorn backend.main:app --host 127.0.0.1 --port "${1:-8000}"
