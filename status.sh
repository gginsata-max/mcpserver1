#!/usr/bin/env bash
CONTAINER_NAME="antigravity-mcp-dashboard"
docker ps --filter "name=$CONTAINER_NAME"
echo "--- Recent Logs ---"
docker logs --tail=25 "$CONTAINER_NAME" 2>/dev/null || true
