"""Database layer exports for Antigravity MCP V3."""

from src.db.connection import (
    CURRENT_SCHEMA_VERSION,
    DB_FILENAME,
    db_exists,
    get_db_path,
    open_db,
)
from src.db.workspace import discover_projects

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "DB_FILENAME",
    "db_exists",
    "discover_projects",
    "get_db_path",
    "open_db",
]
