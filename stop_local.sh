#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f .local.pid ]; then
  echo "No .local.pid found; PAXB does not appear to be running."
  exit 1
fi

pid="$(cat .local.pid)"
if kill -0 "$pid" 2>/dev/null; then
  kill "$pid"
  echo "Stopped PAXB (PID $pid)."
else
  echo "PID $pid is not running."
fi

rm -f .local.pid
