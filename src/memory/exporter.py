"""Render human-readable Markdown summaries from memory_bank.db."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from src.db.connection import db_exists, open_db
from src.memory.store import get_project_summary, query_memory


def render_markdown_report(
    project_root: Path,
    write_file_path: Optional[Path] = None,
    db_override: Optional[Path] = None,
) -> str:
    """Export project status, components, decisions, errors, and flags as Markdown."""
    if not db_exists(project_root, db_override):
        return f"# {project_root.name}\n\nNo `memory_bank.db` found. Run `project_sync` first.\n"

    summary = get_project_summary(project_root, db_override=db_override)
    mem = query_memory(project_root, section="all", limit=50, db_override=db_override)

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        comps = [
            dict(r)
            for r in conn.execute("SELECT key, name, category, layer, description FROM components ORDER BY name").fetchall()
        ]

    lines = [
        f"# {summary['name']} — Memory Bank Report",
        "",
        f"- **Path:** `{summary['path']}`",
        f"- **Stage:** {summary['stage']}",
        f"- **Last Done:** {summary['last_done']}",
        f"- **Next Step:** {summary['next_step']}",
        f"- **Last Indexed:** {summary.get('last_indexed_at') or '-'}",
        "",
        "## Roadmap",
        "| Group | Status | Verification | Notes |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for item in mem.get("roadmap", []):
        lines.append(
            f"| {item['group_name']} | {item['status']} | {item['verification'] or '-'} | {item['notes'] or '-'} |"
        )

    lines.extend(["", "## Architectural Components", ""])
    for comp in comps:
        lines.append(f"- **{comp['name']}** (`{comp['key']}`) — {comp['layer']} / {comp['category']}: {comp['description']}")

    lines.extend(["", "## Recent Decisions", ""])
    for dec in mem.get("decisions", [])[:20]:
        files_txt = f" *(Files: {', '.join(dec['files'])})*" if dec.get("files") else ""
        lines.append(f"### {dec['created_at']} — {dec['title']}")
        lines.append(f"- **Decision:** {dec['decision']}{files_txt}")
        if dec.get("rationale"):
            lines.append(f"- **Rationale:** {dec['rationale']}")
        lines.append("")

    lines.extend(["## Resolved Errors", ""])
    for err in mem.get("errors", [])[:20]:
        files_txt = f" *(Files: {', '.join(err['files'])})*" if err.get("files") else ""
        lines.append(f"### {err['created_at']} — {err['title']}")
        lines.append(f"- **Symptom:** {err['symptom']}{files_txt}")
        if err.get("root_cause"):
            lines.append(f"- **Root Cause:** {err['root_cause']}")
        if err.get("solution"):
            lines.append(f"- **Solution:** {err['solution']}")
        lines.append("")

    lines.extend(["## Feature Flags", "| Flag | Status | Enabled For | Description |", "| :--- | :--- | :--- | :--- |"])
    for flag in mem.get("flags", []):
        lines.append(
            f"| `{flag['name']}` | {flag['status']} | {flag['enabled_for'] or '-'} | {flag['description'] or '-'} |"
        )

    report = "\n".join(lines).rstrip() + "\n"
    if write_file_path is not None:
        write_file_path.write_text(report, encoding="utf-8")
    return report
