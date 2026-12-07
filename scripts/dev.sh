#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export ETHIROLI_DATA="${ETHIROLI_DATA:-$ROOT/data}"
export ETHIROLI_ENGINE_SRC="${ETHIROLI_ENGINE_SRC:-$ROOT/engine/src}"
export ETHIROLI_PYTHON="${ETHIROLI_PYTHON:-$ROOT/.venv/bin/python}"

mkdir -p "$ETHIROLI_DATA"

CARGO_BIN="${CARGO_BIN:-$(command -v cargo || echo "$HOME/.cargo/bin/cargo")}"
NODE_BIN="${NODE_BIN:-$(command -v node || echo "/usr/bin/node")}"

cleanup() {
  if [[ -n "${SERVER_PID:-}" ]]; then kill "$SERVER_PID" 2>/dev/null || true; fi
  if [[ -n "${UI_PID:-}" ]]; then kill "$UI_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT INT TERM

echo "Starting ethiroli-server on http://127.0.0.1:8765 ..."
RUNTIME_ARGS=()
if [[ -f "$ROOT/runtime.toml" ]]; then
  RUNTIME_ARGS=(--runtime "$ROOT/runtime.toml")
fi
"$CARGO_BIN" run --manifest-path "$ROOT/Cargo.toml" -p ethiroli-server -- "${RUNTIME_ARGS[@]}" "$@" &
SERVER_PID=$!

echo "Starting Ethiroli Studio UI on http://localhost:3000 ..."
(cd "$ROOT/ui" && "$NODE_BIN" ./node_modules/next/dist/bin/next dev) &
UI_PID=$!

wait
