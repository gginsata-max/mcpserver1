#!/usr/bin/env python3
"""Compatibility entrypoint delegating to src.server."""

from src.server import main, mcp

__all__ = ["main", "mcp"]

if __name__ == "__main__":
    main()
