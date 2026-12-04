#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export MICRODUCK_RUNTIME="${MICRODUCK_RUNTIME:-$HOME/microduck_rl}"
if [[ ! -x .venv/bin/python ]]; then
  echo '请先运行 ./setup.sh'
  exit 1
fi
exec .venv/bin/python server.py --runtime "$MICRODUCK_RUNTIME" "$@"
