#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="antigravity-mcp-dashboard"
IMAGE_NAME="antigravity-mcp-dashboard:latest"
WORKSPACE_DIR="${1:-${WORKSPACE_DIR:-$(pwd)}}"
BIND_HOST="${DASHBOARD_HOST:-127.0.0.1}"
PORT="${DASHBOARD_PORT:-8321}"
mkdir -p "$WORKSPACE_DIR"

docker rm -f "$CONTAINER_NAME" 2>/dev/null || true
HOST_IPS=$(ip -br addr 2>/dev/null | awk '$2 ~ /UP|UNKNOWN/ && $3 ~ /\./ {print $1 "=" $3}' | cut -d/ -f1 | tr '\n' ',' | sed 's/,$//' || echo "")

echo "Building and starting Antigravity V3 Dashboard..."
docker build -t "$IMAGE_NAME" .

EXTRA_ARGS=()
if [ -d "${HOME}/.gemini" ]; then
  EXTRA_ARGS+=(-v "${HOME}/.gemini:/gemini:ro" -e "GEMINI_DIR=/gemini")
fi

docker run -d \
  --name "$CONTAINER_NAME" \
  --restart unless-stopped \
  --user "$(id -u):$(id -g)" \
  -p "${BIND_HOST}:${PORT}:8321" \
  -v "${WORKSPACE_DIR}:/workspace" \
  "${EXTRA_ARGS[@]}" \
  -e PYTHONUNBUFFERED=1 \
  -e HOME=/tmp \
  -e WORKSPACE_ROOT=/workspace \
  -e HOST_WORKSPACE_ROOT="${WORKSPACE_DIR}" \
  -e HOST_NETWORK_IPS="${HOST_IPS}" \
  -e DASHBOARD_HOST="${BIND_HOST}" \
  -e DASHBOARD_PORT=8321 \
  -e DASHBOARD_TOKEN="${DASHBOARD_TOKEN:-}" \
  "$IMAGE_NAME"

echo "Dashboard:  http://${BIND_HOST}:${PORT}"
echo "MCP (HTTP): http://${BIND_HOST}:${PORT}/mcp"
