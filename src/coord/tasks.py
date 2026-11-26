"""SQLite-backed atomic task management with evidence-gated approval."""

from __future__ import annotations

import datetime
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.connection import db_exists, open_db


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def create_task(
    project_root: Path,
    project: str,
    title: str = "",
    description: str = "",
    requires_approval: bool = True,
    depends_on: str = "",
    created_by: str = "planner",
    tasks_list: Optional[List[Dict[str, Any]]] = None,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Create a single task or a batch of tasks in memory_bank.db."""
    now = _now_iso()
    created_ids: List[str] = []
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.cursor()
        if tasks_list is not None:
            for item in tasks_list:
                t_id = str(item.get("id") or f"task_{uuid.uuid4().hex[:8]}")
                t_proj = str(item.get("project") or project or "general")
                t_title = str(item.get("title") or "Untitled Task")
                t_desc = str(item.get("description") or "")
                t_req = 1 if item.get("requires_approval", True) else 0
                t_dep = str(item.get("depends_on") or "")
                t_creator = str(item.get("created_by") or created_by or "planner")
                t_status = "proposed" if t_req else "approved"
                cur.execute(
                    """
                    INSERT INTO tasks (
                        id, project, title, description, status, requires_approval,
                        analysis_done, progress, depends_on, created_by, updated_by, notes,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, '', '', ?, ?)
                    """,
                    (t_id, t_proj, t_title, t_desc, t_status, t_req, t_dep, t_creator, now, now),
                )
                created_ids.append(t_id)
            return {"status": "success", "batch": True, "count": len(created_ids), "task_ids": created_ids}

        t_id = f"task_{uuid.uuid4().hex[:8]}"
        t_proj = project or "general"
        t_title = title or "Untitled Task"
        t_req = 1 if requires_approval else 0
        t_status = "proposed" if t_req else "approved"
        cur.execute(
            """
            INSERT INTO tasks (
                id, project, title, description, status, requires_approval,
                analysis_done, progress, depends_on, created_by, updated_by, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, '', '', ?, ?)
            """,
            (t_id, t_proj, t_title, description or "", t_status, t_req, depends_on or "", created_by or "planner", now, now),
        )
        return {"status": "success", "batch": False, "task_id": t_id, "title": t_title, "task_status": t_status}


def get_task_list(
    project_root: Path,
    project: str = "",
    status: str = "",
    requires_approval: Optional[bool] = None,
    limit: int = 500,
    db_override: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """List tasks filtered by project, status, and approval flag (read-only)."""
    if not db_exists(project_root, db_override):
        return []
    query = "SELECT * FROM tasks WHERE 1=1"
    params: List[Any] = []
    if project:
        query += " AND project = ?"
        params.append(project)
    if status:
        query += " AND status = ?"
        params.append(status)
    if requires_approval is not None:
        query += " AND requires_approval = ?"
        params.append(1 if requires_approval else 0)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def get_task_by_id(
    project_root: Path,
    task_id: str,
    db_override: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve a single task by ID (read-only)."""
    if not db_exists(project_root, db_override):
        return None
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None


def update_task_fields(
    project_root: Path,
    task_id: str,
    status: str = "",
    progress: Optional[int] = None,
    analysis_done: Optional[bool] = None,
    notes: str = "",
    updated_by: str = "agent",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Update status, progress, analysis_done, or notes on a task."""
    now = _now_iso()
    updates = ["updated_at = ?"]
    params: List[Any] = [now]
    if status:
        updates.append("status = ?")
        params.append(status)
    if progress is not None:
        updates.append("progress = ?")
        params.append(max(0, min(100, int(progress))))
    if analysis_done is not None:
        updates.append("analysis_done = ?")
        params.append(1 if analysis_done else 0)
    if notes:
        updates.append("notes = ?")
        params.append(notes)
    if updated_by:
        updates.append("updated_by = ?")
        params.append(updated_by)
    params.append(task_id)

    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?", params)
        if cur.rowcount == 0:
            return {"status": "error", "message": f"Task '{task_id}' not found."}
    return {"status": "success", "task_id": task_id, "updated_fields": len(updates) - 1}


def approve_task(
    project_root: Path,
    task_id: str,
    caller: str = "agent",
    verification_evidence: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Approve a task; non-web_admin callers must provide concrete verification_evidence."""
    proof = (verification_evidence or "").strip()
    if caller != "web_admin" and not proof:
        raise ValueError("Agent self-approval requires non-empty verification_evidence.")

    now = _now_iso()
    note_add = f" | [Approved ({caller})]: {proof}" if proof else ""
    note_init = f"[Approved ({caller})]: {proof}" if proof else ""
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET status = 'approved',
                updated_by = ?,
                notes = CASE WHEN notes = '' THEN ? ELSE notes || ? END,
                updated_at = ?
            WHERE id = ?
            """,
            (caller, note_init, note_add, now, task_id),
        )
        if cur.rowcount == 0:
            return {"status": "error", "message": f"Task '{task_id}' not found."}
    return {"status": "success", "task_id": task_id, "status_now": "approved", "approved_by": caller}


def batch_approve_tasks(
    project_root: Path,
    task_ids: List[str],
    caller: str = "agent",
    verification_evidence: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Batch-approve proposed tasks; non-web_admin callers must provide verification_evidence."""
    if not task_ids:
        return {"status": "success", "approved_count": 0}
    proof = (verification_evidence or "").strip()
    if caller != "web_admin" and not proof:
        raise ValueError("Agent batch approval requires non-empty verification_evidence.")

    now = _now_iso()
    note_add = f" | [Batch Approved ({caller})]: {proof}" if proof else ""
    note_init = f"[Batch Approved ({caller})]: {proof}" if proof else ""
    placeholders = ",".join("?" for _ in task_ids)
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(
            f"""
            UPDATE tasks
            SET status = 'approved',
                updated_by = ?,
                notes = CASE WHEN notes = '' THEN ? ELSE notes || ? END,
                updated_at = ?
            WHERE id IN ({placeholders}) AND status = 'proposed'
            """,
            [caller, note_init, note_add, now, *task_ids],
        )
        affected = cur.rowcount
    return {"status": "success", "approved_count": affected, "requested_count": len(task_ids), "approved_by": caller}


def reject_task(
    project_root: Path,
    task_id: str,
    reason: str = "",
    caller: str = "agent",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Reject a task with a mandatory reason."""
    if not reason.strip():
        raise ValueError("Rejecting a task requires a non-empty reason.")
    now = _now_iso()
    with open_db(project_root, db_override=db_override) as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET status = 'rejected',
                notes = CASE WHEN notes = '' THEN ? ELSE notes || ' | Rejected: ' || ? END,
                updated_by = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (f"Rejected: {reason.strip()}", reason.strip(), caller, now, task_id),
        )
        if cur.rowcount == 0:
            return {"status": "error", "message": f"Task '{task_id}' not found."}
    return {"status": "success", "task_id": task_id, "status_now": "rejected", "rejected_by": caller}


def get_tasks_summary(
    project_root: Path,
    project: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return aggregated task counts (read-only)."""
    empty = {
        "project": project or "all",
        "total": 0,
        "proposed": 0,
        "approved": 0,
        "in_progress": 0,
        "done": 0,
        "rejected": 0,
        "blocked": 0,
        "pending_approval": 0,
    }
    if not db_exists(project_root, db_override):
        return empty

    where = "WHERE project = ?" if project else ""
    params = [project] if project else []
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'proposed' THEN 1 ELSE 0 END) AS proposed,
                SUM(CASE WHEN status = 'approved' THEN 1 ELSE 0 END) AS approved,
                SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) AS in_progress,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done,
                SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
                SUM(CASE WHEN status = 'blocked' THEN 1 ELSE 0 END) AS blocked,
                SUM(CASE WHEN requires_approval = 1 AND status = 'proposed' THEN 1 ELSE 0 END) AS pending_approval
            FROM tasks {where}
            """,
            params,
        ).fetchone()
    if not row:
        return empty
    return {
        "project": project or "all",
        "total": row["total"] or 0,
        "proposed": row["proposed"] or 0,
        "approved": row["approved"] or 0,
        "in_progress": row["in_progress"] or 0,
        "done": row["done"] or 0,
        "rejected": row["rejected"] or 0,
        "blocked": row["blocked"] or 0,
        "pending_approval": row["pending_approval"] or 0,
    }
