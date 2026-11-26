"""Structured memory persistence (decisions, errors, roadmap, flags, libraries, FTS5)."""

from __future__ import annotations

import datetime
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.connection import db_exists, open_db


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _normalize_files(affected_files: Optional[List[str] | str]) -> List[str]:
    if not affected_files:
        return []
    if isinstance(affected_files, str):
        raw = [part.strip() for part in affected_files.replace(";", ",").split(",")]
    else:
        raw = [str(part).strip() for part in affected_files]
    return [p for p in dict.fromkeys(raw) if p]


def _link_files_and_fts(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: int,
    title: str,
    body: str,
    files: List[str],
) -> None:
    cur = conn.cursor()
    for fpath in files:
        cur.execute(
            "INSERT INTO memory_file_links (entity_type, entity_id, file_path) VALUES (?, ?, ?)",
            (entity_type, entity_id, fpath),
        )
    cur.execute(
        "INSERT INTO fts_memory (entity_type, entity_id, title, body, files) VALUES (?, ?, ?, ?, ?)",
        (entity_type, str(entity_id), title, body, ", ".join(files)),
    )


def record_decision(
    project_root: Path,
    title: str,
    decision: str,
    rationale: str = "",
    affected_files: Optional[List[str] | str] = None,
    created_at: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Record an architectural decision and link affected files."""
    files = _normalize_files(affected_files)
    ts = created_at or _now_iso()
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO decisions (title, decision, rationale, created_at) VALUES (?, ?, ?, ?)",
            (title.strip(), decision.strip(), rationale.strip(), ts),
        )
        dec_id = int(cur.lastrowid)
        _link_files_and_fts(conn, "decision", dec_id, title.strip(), f"{decision}\n{rationale}", files)
    return {"id": dec_id, "title": title.strip(), "files": files, "created_at": ts}


def record_error(
    project_root: Path,
    title: str,
    symptom: str,
    root_cause: str = "",
    solution: str = "",
    affected_files: Optional[List[str] | str] = None,
    created_at: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Record a resolved error/bug and link affected files."""
    files = _normalize_files(affected_files)
    ts = created_at or _now_iso()
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO errors (title, symptom, root_cause, solution, created_at) VALUES (?, ?, ?, ?, ?)",
            (title.strip(), symptom.strip(), root_cause.strip(), solution.strip(), ts),
        )
        err_id = int(cur.lastrowid)
        body = f"{symptom}\n{root_cause}\n{solution}"
        _link_files_and_fts(conn, "error", err_id, title.strip(), body, files)
    return {"id": err_id, "title": title.strip(), "files": files, "created_at": ts}


def record_progress(
    project_root: Path,
    last_done: str = "",
    next_step: str = "",
    stage: str = "",
    group_name: str = "",
    status: str = "",
    verification: str = "",
    notes: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Update session stage/last_done/next_step in meta and optionally upsert a roadmap group."""
    ts = _now_iso()
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.cursor()
        for key, val in (("stage", stage), ("last_done", last_done), ("next_step", next_step)):
            if val and val.strip():
                cur.execute(
                    """
                    INSERT INTO meta (key, value, updated_at) VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (key, val.strip(), ts),
                )
        if group_name and group_name.strip():
            cur.execute(
                """
                INSERT INTO roadmap_items (group_name, status, verification, notes, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(group_name) DO UPDATE SET
                    status = excluded.status,
                    verification = CASE WHEN excluded.verification != '' THEN excluded.verification ELSE roadmap_items.verification END,
                    notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE roadmap_items.notes END,
                    updated_at = excluded.updated_at
                """,
                (group_name.strip(), (status or "Devam Ediyor").strip(), verification.strip(), notes.strip(), ts),
            )
    return {"status": "ok", "updated_at": ts}


def record_feature_flag(
    project_root: Path,
    flag_name: str,
    status: str = "Kapalı",
    enabled_for: str = "",
    condition: str = "",
    description: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Create or update a feature flag entry in memory_bank.db."""
    ts = _now_iso()
    clean = flag_name.strip()
    with open_db(project_root, db_override=db_override) as conn:
        conn.execute(
            """
            INSERT INTO feature_flags (name, description, status, enabled_for, condition, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                description = CASE WHEN excluded.description != '' THEN excluded.description ELSE feature_flags.description END,
                status = excluded.status,
                enabled_for = CASE WHEN excluded.enabled_for != '' THEN excluded.enabled_for ELSE feature_flags.enabled_for END,
                condition = CASE WHEN excluded.condition != '' THEN excluded.condition ELSE feature_flags.condition END,
                updated_at = excluded.updated_at
            """,
            (clean, description.strip(), status.strip(), enabled_for.strip(), condition.strip(), ts),
        )
    return {"name": clean, "status": status.strip(), "updated_at": ts}


def approve_library(
    project_root: Path,
    library_name: str,
    version: str = "",
    reason: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Approve a library in approved_libraries."""
    ts = _now_iso()
    clean = library_name.strip()
    with open_db(project_root, db_override=db_override) as conn:
        conn.execute(
            """
            INSERT INTO approved_libraries (name, version, reason, approved_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                version = excluded.version,
                reason = excluded.reason,
                approved_at = excluded.approved_at
            """,
            (clean, version.strip(), reason.strip(), ts),
        )
    return {"name": clean, "version": version.strip(), "approved_at": ts}


def check_library(
    project_root: Path,
    library_name: str,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Check whether a library is approved in memory_bank.db."""
    if not db_exists(project_root, db_override):
        return {"approved": False, "name": library_name.strip(), "exists": False}
    clean = library_name.strip().lower()
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        row = conn.execute(
            "SELECT * FROM approved_libraries WHERE lower(name) = ?",
            (clean,),
        ).fetchone()
    if row:
        return {"approved": True, **dict(row)}
    return {"approved": False, "name": library_name.strip(), "exists": True}


def get_project_summary(
    project_root: Path,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Read high-level project status without creating files on disk."""
    if not db_exists(project_root, db_override):
        return {
            "initialized": False,
            "name": project_root.name,
            "path": str(project_root),
            "stage": "Not Indexed",
            "last_done": "-",
            "next_step": "Run project_sync to index codebase and import any legacy memory-bank.",
            "counts": {},
        }

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta").fetchall()}
        counts = {}
        for tbl in (
            "files",
            "symbols",
            "db_models",
            "api_endpoints",
            "api_clients",
            "events",
            "test_links",
            "components",
            "decisions",
            "errors",
            "feature_flags",
            "tasks",
        ):
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE requires_approval = 1 AND status = 'proposed'"
        ).fetchone()[0]
        counts["pending_approval"] = pending

    return {
        "initialized": True,
        "name": project_root.name,
        "path": str(project_root),
        "schema_version": meta.get("schema_version", "3"),
        "stage": meta.get("stage", "Active"),
        "last_done": meta.get("last_done", "-"),
        "next_step": meta.get("next_step", "-"),
        "last_indexed_at": meta.get("last_indexed_at", ""),
        "legacy_imported_at": meta.get("legacy_imported_at", ""),
        "counts": counts,
    }


def query_memory(
    project_root: Path,
    section: str = "all",
    search: str = "",
    file_path: str = "",
    limit: int = 50,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Query decisions, errors, roadmap, feature flags, and libraries (read-only)."""
    if not db_exists(project_root, db_override):
        return {"initialized": False, "decisions": [], "errors": [], "roadmap": [], "flags": [], "libraries": []}

    sec = (section or "all").strip().lower()
    q = (search or "").strip()
    fpath = (file_path or "").strip()

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        out: Dict[str, Any] = {"initialized": True}

        if sec in ("all", "decisions"):
            sql = "SELECT * FROM decisions"
            params: List[Any] = []
            clauses: List[str] = []
            if q:
                clauses.append("(title LIKE ? OR decision LIKE ? OR rationale LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
            if fpath:
                clauses.append(
                    "id IN (SELECT entity_id FROM memory_file_links WHERE entity_type = 'decision' AND file_path LIKE ?)"
                )
                params.append(f"%{fpath}%")
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(limit)
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            for row in rows:
                links = conn.execute(
                    "SELECT file_path FROM memory_file_links WHERE entity_type = 'decision' AND entity_id = ?",
                    (row["id"],),
                ).fetchall()
                row["files"] = [l["file_path"] for l in links]
            out["decisions"] = rows

        if sec in ("all", "errors"):
            sql = "SELECT * FROM errors"
            params = []
            clauses = []
            if q:
                clauses.append("(title LIKE ? OR symptom LIKE ? OR root_cause LIKE ? OR solution LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])
            if fpath:
                clauses.append(
                    "id IN (SELECT entity_id FROM memory_file_links WHERE entity_type = 'error' AND file_path LIKE ?)"
                )
                params.append(f"%{fpath}%")
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(limit)
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            for row in rows:
                links = conn.execute(
                    "SELECT file_path FROM memory_file_links WHERE entity_type = 'error' AND entity_id = ?",
                    (row["id"],),
                ).fetchall()
                row["files"] = [l["file_path"] for l in links]
            out["errors"] = rows

        if sec in ("all", "roadmap", "progress"):
            rows = conn.execute("SELECT * FROM roadmap_items ORDER BY id ASC LIMIT ?", (limit,)).fetchall()
            out["roadmap"] = [dict(r) for r in rows]

        if sec in ("all", "flags", "feature_flags"):
            rows = conn.execute("SELECT * FROM feature_flags ORDER BY name ASC LIMIT ?", (limit,)).fetchall()
            out["flags"] = [dict(r) for r in rows]

        if sec in ("all", "libraries", "libs"):
            rows = conn.execute("SELECT * FROM approved_libraries ORDER BY name ASC LIMIT ?", (limit,)).fetchall()
            out["libraries"] = [dict(r) for r in rows]

        return out
