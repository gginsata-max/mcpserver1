#!/usr/bin/env bash
CONTAINER_NAME="antigravity-mcp-dashboard"
echo "Stopping $CONTAINER_NAME..."
docker stop "$CONTAINER_NAME" 2>/dev/null || true
docker rm "$CONTAINER_NAME" 2>/dev/null || true
echo "Stopped."
