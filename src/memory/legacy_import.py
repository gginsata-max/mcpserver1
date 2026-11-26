"""Non-destructive importer for legacy memory-bank/*.md and code_index.sqlite."""

from __future__ import annotations

import datetime
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.connection import open_db
from src.memory.store import (
    approve_library,
    record_decision,
    record_error,
    record_feature_flag,
    record_progress,
)

FILE_PATH_RE = re.compile(r"`([A-Za-z0-9_./\-]+\.[A-Za-z0-9]+)`")
DECISION_HEADING_RE = re.compile(r"^#{2,3}\s+(?:\[)?(\d{4}-\d{2}-\d{2})[\]:\-\s]+(.+)$")


def _extract_files(text: str) -> List[str]:
    found = FILE_PATH_RE.findall(text or "")
    return list(dict.fromkeys(f for f in found if "/" in f or f.endswith((".py", ".js", ".html", ".md", ".yml", ".json"))))


def _import_ilerleme(project_root: Path, mb_dir: Path, db_override: Optional[Path]) -> int:
    fpath = mb_dir / "ilerleme.md"
    if not fpath.is_file():
        return 0
    text = fpath.read_text(encoding="utf-8", errors="ignore")
    stage = last_done = next_step = ""
    count = 0
    for line in text.splitlines():
        if line.startswith("- **Aşama:**"):
            stage = line.replace("- **Aşama:**", "").strip()
        elif line.startswith("- **Son Yapılan İş:**"):
            last_done = line.replace("- **Son Yapılan İş:**", "").strip()
        elif line.startswith("- **Sıradaki İş:**"):
            next_step = line.replace("- **Sıradaki İş:**", "").strip()
        elif "|" in line and not line.startswith("| :---") and not line.startswith("| Özellik") and not line.startswith("| Aşama"):
            cols = [c.strip() for c in line.split("|")[1:-1]]
            if len(cols) >= 3 and cols[0]:
                record_progress(
                    project_root,
                    group_name=cols[0].replace("**", ""),
                    status=cols[1] if len(cols) == 4 else cols[2],
                    verification=cols[2] if len(cols) == 4 else (cols[3] if len(cols) > 3 else ""),
                    notes=cols[3] if len(cols) == 4 else (cols[4] if len(cols) > 4 else ""),
                    db_override=db_override,
                )
                count += 1
    if stage or last_done or next_step:
        record_progress(project_root, last_done=last_done, next_step=next_step, stage=stage, db_override=db_override)
    return count


def _import_decisions(project_root: Path, mb_dir: Path, db_override: Optional[Path]) -> int:
    fpath = mb_dir / "karar-gunlugu.md"
    if not fpath.is_file():
        return 0
    text = fpath.read_text(encoding="utf-8", errors="ignore")
    blocks: List[Dict[str, str]] = []
    current: Optional[Dict[str, str]] = None
    for line in text.splitlines():
        m = DECISION_HEADING_RE.match(line.strip())
        if m:
            if current:
                blocks.append(current)
            current = {"date": m.group(1), "title": m.group(2).strip(), "body": ""}
        elif current is not None:
            current["body"] += line + "\n"
    if current:
        blocks.append(current)

    for blk in blocks:
        body = blk["body"].strip()
        files = _extract_files(body)
        record_decision(
            project_root,
            title=blk["title"],
            decision=body[:1200] or blk["title"],
            rationale="Imported from legacy karar-gunlugu.md",
            affected_files=files,
            created_at=blk["date"],
            db_override=db_override,
        )
    return len(blocks)


def _import_errors(project_root: Path, mb_dir: Path, db_override: Optional[Path]) -> int:
    fpath = mb_dir / "hata-gunlugu.md"
    if not fpath.is_file():
        return 0
    text = fpath.read_text(encoding="utf-8", errors="ignore")
    blocks: List[Dict[str, str]] = []
    current: Optional[Dict[str, str]] = None
    for line in text.splitlines():
        m = DECISION_HEADING_RE.match(line.strip())
        if m:
            if current:
                blocks.append(current)
            current = {"date": m.group(1), "title": m.group(2).strip(), "body": ""}
        elif current is not None:
            current["body"] += line + "\n"
    if current:
        blocks.append(current)

    for blk in blocks:
        body = blk["body"].strip()
        files = _extract_files(body)
        record_error(
            project_root,
            title=blk["title"],
            symptom=body[:1000] or blk["title"],
            solution="Imported from legacy hata-gunlugu.md",
            affected_files=files,
            created_at=blk["date"],
            db_override=db_override,
        )
    return len(blocks)


def _import_flags_and_libs(project_root: Path, mb_dir: Path, db_override: Optional[Path]) -> int:
    count = 0
    flag_file = mb_dir / "ozellik-bayraklari.md"
    if flag_file.is_file():
        for line in flag_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "|" in line and not line.startswith("| :---") and not line.startswith("| Bayrak"):
                cols = [c.strip() for c in line.split("|")[1:-1]]
                if len(cols) >= 3 and cols[0]:
                    record_feature_flag(
                        project_root,
                        flag_name=cols[0].replace("`", ""),
                        description=cols[1],
                        status=cols[2],
                        enabled_for=cols[3] if len(cols) > 3 else "",
                        condition=cols[4] if len(cols) > 4 else "",
                        db_override=db_override,
                    )
                    count += 1
    lib_file = mb_dir / "kutuphaneler.md"
    if lib_file.is_file():
        for line in lib_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith(("- `", "* `")):
                parts = s[2:].split("`")
                if len(parts) >= 2 and parts[1]:
                    approve_library(
                        project_root,
                        library_name=parts[1],
                        reason=parts[2].strip(" -()") if len(parts) > 2 else "Legacy approved",
                        db_override=db_override,
                    )
                    count += 1
    return count


def _import_legacy_sqlite(project_root: Path, mb_dir: Path, db_override: Optional[Path]) -> int:
    legacy_db = mb_dir / "code_index.sqlite"
    if not legacy_db.is_file():
        return 0
    imported = 0
    try:
        src = sqlite3.connect(f"file:{legacy_db}?mode=ro", uri=True, timeout=3.0)
        src.row_factory = sqlite3.Row
    except sqlite3.Error:
        return 0

    try:
        with open_db(project_root, db_override=db_override) as dst:
            tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "tasks" in tables:
                for row in src.execute("SELECT * FROM tasks").fetchall():
                    dst.execute(
                        """
                        INSERT OR IGNORE INTO tasks (
                            id, project, title, description, status, requires_approval,
                            analysis_done, progress, depends_on, created_by, updated_by, notes,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row["id"],
                            row["project"],
                            row["title"],
                            row["description"] or "",
                            row["status"] or "proposed",
                            row["requires_approval"],
                            row["analysis_done"],
                            row["progress"],
                            row["depends_on"] or "",
                            row["created_by"] or "planner",
                            row["updated_by"] or "",
                            row["notes"] or "",
                            row["created_at"],
                            row["updated_at"],
                        ),
                    )
                    imported += 1
            if "blackboard" in tables:
                for row in src.execute("SELECT * FROM blackboard ORDER BY id ASC LIMIT 200").fetchall():
                    dst.execute(
                        "INSERT INTO blackboard (agent_id, topic, payload_json, created_at) VALUES (?, ?, ?, ?)",
                        (row["agent_id"], row["topic"], row["payload_json"], row["created_at"]),
                    )
                    imported += 1
    finally:
        src.close()
    return imported


def import_legacy_memory_bank(
    project_root: Path,
    force: bool = False,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Non-destructively import legacy memory-bank/ markdown and code_index.sqlite once."""
    mb_dir = project_root / "memory-bank"
    if not mb_dir.is_dir():
        mb_dir = project_root / ".memory_bank"
    if not mb_dir.is_dir():
        return {"imported": False, "reason": "no_legacy_dir"}

    with open_db(project_root, db_override=db_override) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'legacy_imported_at'").fetchone()
        if row and not force:
            return {"imported": False, "reason": "already_imported", "imported_at": row["value"]}

    roadmap_cnt = _import_ilerleme(project_root, mb_dir, db_override)
    decisions_cnt = _import_decisions(project_root, mb_dir, db_override)
    errors_cnt = _import_errors(project_root, mb_dir, db_override)
    flags_libs_cnt = _import_flags_and_libs(project_root, mb_dir, db_override)
    sqlite_cnt = _import_legacy_sqlite(project_root, mb_dir, db_override)

    ts = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    with open_db(project_root, db_override=db_override) as conn:
        conn.execute(
            """
            INSERT INTO meta (key, value, updated_at) VALUES ('legacy_imported_at', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (ts, ts),
        )

    return {
        "imported": True,
        "roadmap": roadmap_cnt,
        "decisions": decisions_cnt,
        "errors": errors_cnt,
        "flags_and_libs": flags_libs_cnt,
        "sqlite_rows": sqlite_cnt,
        "imported_at": ts,
    }
