#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ "${1:-}" = "--background" ]; then
  nohup "$0" > local.log 2>&1 &
  echo $! > .local.pid
  echo "Started PAXB locally with PID $(cat .local.pid)"
  echo "Open http://127.0.0.1:7860"
  exit 0
fi

PYTHON_BIN="${PYTHON_BIN:-python3.12}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN=python3
fi

if [ ! -d .venv ]; then
  "$PYTHON_BIN" -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/python run_local.py
