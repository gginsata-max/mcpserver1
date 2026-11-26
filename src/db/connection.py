"""SQLite connection management with WAL mode, readonly guard, and .git/info/exclude."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from src.config import auto_git_exclude_enabled
from src.db.schema import CURRENT_SCHEMA_VERSION, ensure_schema

DB_FILENAME = "memory_bank.db"


def get_db_path(project_root: Path, db_override: Optional[Path] = None) -> Path:
    """Return the single-file memory_bank.db path inside a project root."""
    if db_override is not None:
        return db_override
    return project_root / DB_FILENAME


def db_exists(project_root: Path, db_override: Optional[Path] = None) -> bool:
    """Return True only if memory_bank.db already exists on disk."""
    return get_db_path(project_root, db_override).is_file()


def ensure_git_info_exclude(project_root: Path) -> None:
    """Add memory_bank.db* to .git/info/exclude without modifying tracked .gitignore."""
    if not auto_git_exclude_enabled():
        return
    git_info = project_root / ".git" / "info"
    if not git_info.is_dir():
        return
    exclude_file = git_info / "exclude"
    try:
        existing = exclude_file.read_text(encoding="utf-8", errors="ignore") if exclude_file.exists() else ""
        lines = set(existing.splitlines())
        additions = [pat for pat in ("memory_bank.db", "memory_bank.db-wal", "memory_bank.db-shm") if pat not in lines]
        if additions:
            prefix = "\n" if existing and not existing.endswith("\n") else ""
            with open(exclude_file, "a", encoding="utf-8") as fh:
                fh.write(prefix + "\n".join(additions) + "\n")
    except OSError:
        pass


@contextmanager
def open_db(
    project_root: Path,
    readonly: bool = False,
    db_override: Optional[Path] = None,
) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection to memory_bank.db with WAL and busy_timeout."""
    db_path = get_db_path(project_root, db_override)
    if readonly:
        if not db_path.is_file():
            raise FileNotFoundError(f"memory_bank.db not found at {db_path}")
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
        finally:
            conn.close()
        return

    db_path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not db_path.exists()
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        row = None
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        except sqlite3.Error:
            row = None
        if is_new or row is None or int(row["value"]) < CURRENT_SCHEMA_VERSION:
            ensure_schema(conn)
        if db_override is None:
            ensure_git_info_exclude(project_root)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
