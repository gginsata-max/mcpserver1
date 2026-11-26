"""Atomic file locks (Collision Guard) and shared SQLite blackboard."""

from __future__ import annotations

import datetime
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.connection import db_exists, open_db


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def acquire_file_lock(
    project_root: Path,
    agent_id: str,
    file_path: str,
    lock_type: str = "write",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Atomically acquire a write lock using BEGIN IMMEDIATE to prevent race conditions."""
    clean_path = Path(file_path).as_posix().strip()
    now = _now_iso()
    with open_db(project_root, db_override=db_override) as conn:
        conn.commit()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM file_locks WHERE file_path = ?", (clean_path,)).fetchone()
            if existing:
                if existing["locked_by_agent_id"] == agent_id:
                    conn.commit()
                    return {"acquired": True, "file_path": clean_path, "locked_by": agent_id, "message": "Already held by agent."}
                conn.rollback()
                return {
                    "acquired": False,
                    "file_path": clean_path,
                    "locked_by": existing["locked_by_agent_id"],
                    "lock_type": existing["lock_type"],
                    "acquired_at": existing["acquired_at"],
                    "message": f"Collision: '{clean_path}' is locked by '{existing['locked_by_agent_id']}'. Switch to Single Writer.",
                }
            conn.execute(
                "INSERT INTO file_locks (file_path, locked_by_agent_id, lock_type, acquired_at) VALUES (?, ?, ?, ?)",
                (clean_path, agent_id, lock_type, now),
            )
            conn.commit()
            return {"acquired": True, "file_path": clean_path, "locked_by": agent_id, "acquired_at": now, "message": "Lock acquired."}
        except sqlite3.IntegrityError:
            conn.rollback()
            return {"acquired": False, "file_path": clean_path, "message": "Lock contention detected."}


def release_file_lock(
    project_root: Path,
    agent_id: str,
    file_path: str,
    db_override: Optional[Path] = None,
) -> bool:
    """Release a lock held by agent_id."""
    clean_path = Path(file_path).as_posix().strip()
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(
            "DELETE FROM file_locks WHERE file_path = ? AND locked_by_agent_id = ?",
            (clean_path, agent_id),
        )
        return cur.rowcount > 0


def list_file_locks(
    project_root: Path,
    db_override: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """List active file locks (read-only)."""
    if not db_exists(project_root, db_override):
        return []
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM file_locks ORDER BY acquired_at DESC").fetchall()]


def reset_all_file_locks(
    project_root: Path,
    db_override: Optional[Path] = None,
) -> int:
    """Force-clear all file locks."""
    if not db_exists(project_root, db_override):
        return 0
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute("DELETE FROM file_locks")
        return cur.rowcount


def post_to_blackboard(
    project_root: Path,
    agent_id: str,
    topic: str,
    payload: Any,
    db_override: Optional[Path] = None,
) -> int:
    """Persist a shared agent finding to the SQLite blackboard."""
    now = _now_iso()
    payload_str = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(
            "INSERT INTO blackboard (agent_id, topic, payload_json, created_at) VALUES (?, ?, ?, ?)",
            (agent_id, topic.strip().lower(), payload_str, now),
        )
        return int(cur.lastrowid)


def get_from_blackboard(
    project_root: Path,
    topic: str = "",
    limit: int = 50,
    db_override: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Read blackboard entries (read-only)."""
    if not db_exists(project_root, db_override):
        return []
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        if topic:
            rows = conn.execute(
                "SELECT * FROM blackboard WHERE topic = ? ORDER BY id DESC LIMIT ?",
                (topic.strip().lower(), limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM blackboard ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            parsed = json.loads(r["payload_json"])
        except Exception:
            parsed = r["payload_json"]
        out.append(
            {
                "id": r["id"],
                "agent_id": r["agent_id"],
                "topic": r["topic"],
                "payload": parsed,
                "created_at": r["created_at"],
            }
        )
    return out


def clear_blackboard(
    project_root: Path,
    topic: str = "",
    db_override: Optional[Path] = None,
) -> int:
    """Clear blackboard entries by topic or all."""
    if not db_exists(project_root, db_override):
        return 0
    with open_db(project_root, db_override=db_override) as conn:
        if topic:
            cur = conn.execute("DELETE FROM blackboard WHERE topic = ?", (topic.strip().lower(),))
        else:
            cur = conn.execute("DELETE FROM blackboard")
        return cur.rowcount
