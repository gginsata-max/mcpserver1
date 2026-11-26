#!/usr/bin/env bash
set -euo pipefail

# Portable stdio MCP launcher for Desktop clients (Claude Desktop, Cursor, Windsurf, Gemini CLI)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}${PYTHONPATH:+:${PYTHONPATH}}"

if [[ $# -ge 1 && -n "${1:-}" ]]; then
  export WORKSPACE_ROOT="$1"
fi

if [[ -n "${PYTHON_BIN:-}" && -x "${PYTHON_BIN}" ]]; then
  PY="$PYTHON_BIN"
elif [[ -x "${SCRIPT_DIR}/.venv/bin/python" ]]; then
  PY="${SCRIPT_DIR}/.venv/bin/python"
elif [[ -x "${HOME}/.gemini/config/mcp/venv/bin/python" ]]; then
  PY="${HOME}/.gemini/config/mcp/venv/bin/python"
else
  PY="$(command -v python3 || command -v python)"
fi

exec "$PY" -m src.server
