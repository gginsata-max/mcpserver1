"""Antigravity MCP & Code Memory V3 Server (12 high-signal tools + optional web/HTTP)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from mcp.server.mcpserver import MCPServer

from src.analysis.queries import (
    get_architecture_map,
    get_file_brief,
    run_code_search,
    run_impact_analysis,
)
from src.assets import list_assets, read_asset
from src.config import get_dashboard_host, get_dashboard_port, get_workspace_root, is_project_dir, resolve_project_root
from src.db.connection import db_exists
from src.db.workspace import discover_projects
from src.coord.locks_bb import (
    acquire_file_lock,
    clear_blackboard,
    get_from_blackboard,
    list_file_locks,
    post_to_blackboard,
    release_file_lock,
)
from src.coord.tasks import (
    approve_task,
    batch_approve_tasks,
    create_task,
    get_task_by_id,
    get_task_list,
    get_tasks_summary,
    reject_task,
    update_task_fields,
)
from src.indexer.engine import sync_project
from src.memory.exporter import render_markdown_report
from src.memory.store import (
    approve_library,
    check_library,
    get_project_summary,
    query_memory,
    record_decision,
    record_error,
    record_feature_flag,
    record_progress,
)
from src.web.routes import register_web_routes

mcp = MCPServer("memory-bank-manager")
register_web_routes(mcp)


@mcp.tool()
def project_status(project_path: str = "") -> str:
    """Get project memory_bank.db status, or list all workspace projects when called from a Desktop client with empty/list path (read-only)."""
    ws = get_workspace_root()
    cleaned = (project_path or "").strip()
    if cleaned.lower() in ("list", "all", "*"):
        projects = discover_projects(ws)
        for p in projects:
            proot = Path(p["path"])
            if db_exists(proot):
                p["summary"] = get_project_summary(proot).get("counts", {})
        return json.dumps({"mode": "workspace_overview", "workspace_root": str(ws), "projects": projects}, indent=2, ensure_ascii=False)

    root = resolve_project_root(cleaned, ws)
    if not cleaned and (root == ws or (not db_exists(root) and not is_project_dir(root))):
        projects = discover_projects(ws)
        for p in projects:
            proot = Path(p["path"])
            if db_exists(proot):
                p["summary"] = get_project_summary(proot).get("counts", {})
        return json.dumps({"mode": "workspace_overview", "workspace_root": str(ws), "projects": projects}, indent=2, ensure_ascii=False)

    summary = get_project_summary(root)
    return json.dumps(summary, indent=2, ensure_ascii=False)


@mcp.tool()
def project_sync(project_path: str = "", full: bool = False, import_legacy: bool = True) -> str:
    """Incrementally index Python/JS/TS/HTML, routes, HTTP clients, EventBus, tests, config, and import legacy memory-bank."""
    root = resolve_project_root(project_path)
    res = sync_project(root, full=full, import_legacy=import_legacy)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def file_brief(file_path: str, project_path: str = "") -> str:
    """Single-call briefing for a file: symbols, exposed routes, callers, events, flags, tests, decisions, errors, and locks."""
    root = resolve_project_root(project_path)
    res = get_file_brief(root, file_path)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def impact_analysis(target: str, target_type: str = "auto", project_path: str = "") -> str:
    """Analyze blast radius for a file, symbol, API route, event topic, or feature flag, including target pytest files."""
    root = resolve_project_root(project_path)
    res = run_impact_analysis(root, target, target_type=target_type)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def code_search(query: str, scope: str = "all", limit: int = 25, project_path: str = "") -> str:
    """Fast FTS5 search across indexed symbols, routes, models, events, and memory records (scope: all|code|memory)."""
    root = resolve_project_root(project_path)
    res = run_code_search(root, query, scope=scope, limit=limit)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def architecture_map(scope: str = "components", filter_name: str = "", project_path: str = "") -> str:
    """Inspect architectural map by scope: components, models, routes, clients, events, flags, tests, or files."""
    root = resolve_project_root(project_path)
    res = get_architecture_map(root, scope=scope, filter_name=filter_name)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def memory_record(
    record_type: str,
    title: str = "",
    detail: str = "",
    rationale_or_cause: str = "",
    solution_or_condition: str = "",
    affected_files: str = "",
    status: str = "",
    extra: str = "",
    project_path: str = "",
) -> str:
    """Record decision, error, progress, flag, or library (check/approve) into memory_bank.db."""
    root = resolve_project_root(project_path)
    rtype = record_type.strip().lower()
    if rtype == "decision":
        res = record_decision(root, title=title, decision=detail, rationale=rationale_or_cause, affected_files=affected_files)
    elif rtype == "error":
        res = record_error(
            root,
            title=title,
            symptom=detail,
            root_cause=rationale_or_cause,
            solution=solution_or_condition,
            affected_files=affected_files,
        )
    elif rtype == "progress":
        res = record_progress(
            root,
            last_done=detail,
            next_step=rationale_or_cause,
            stage=status,
            group_name=title,
            status=extra,
            notes=solution_or_condition,
        )
    elif rtype == "flag":
        res = record_feature_flag(
            root,
            flag_name=title,
            status=status or "Kapalı",
            enabled_for=extra,
            condition=solution_or_condition,
            description=detail,
        )
    elif rtype == "library_check":
        res = check_library(root, library_name=title)
    elif rtype == "library_approve":
        res = approve_library(root, library_name=title, version=extra, reason=detail)
    else:
        return json.dumps({"error": f"Unknown record_type '{record_type}'. Use decision|error|progress|flag|library_check|library_approve."})
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def memory_query(
    section: str = "all",
    search: str = "",
    file_path: str = "",
    limit: int = 50,
    project_path: str = "",
) -> str:
    """Query decisions, errors, roadmap, flags, and approved libraries from memory_bank.db (read-only)."""
    root = resolve_project_root(project_path)
    res = query_memory(root, section=section, search=search, file_path=file_path, limit=limit)
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def task_manage(
    action: str,
    project: str = "",
    task_id: str = "",
    title: str = "",
    description: str = "",
    status: str = "",
    progress: Optional[int] = None,
    analysis_done: Optional[bool] = None,
    notes: str = "",
    requires_approval: bool = True,
    depends_on: str = "",
    tasks_json: str = "",
    verification_evidence: str = "",
    reason: str = "",
    project_path: str = "",
) -> str:
    """Manage SQLite tasks: action = create|list|get|update|approve|reject|summary (agent approvals require evidence)."""
    root = resolve_project_root(project_path)
    act = action.strip().lower()
    if act == "create":
        parsed_list = None
        if tasks_json.strip():
            parsed_list = json.loads(tasks_json)
        res = create_task(
            root,
            project=project,
            title=title,
            description=description,
            requires_approval=requires_approval,
            depends_on=depends_on,
            tasks_list=parsed_list,
        )
    elif act == "list":
        res = get_task_list(root, project=project, status=status)
    elif act == "get":
        res = get_task_by_id(root, task_id) or {"error": f"Task '{task_id}' not found."}
    elif act == "update":
        res = update_task_fields(root, task_id=task_id, status=status, progress=progress, analysis_done=analysis_done, notes=notes)
    elif act == "approve":
        # Always enforce caller="agent" on MCP tool calls
        res = approve_task(root, task_id=task_id, caller="agent", verification_evidence=verification_evidence or reason)
    elif act == "batch_approve":
        ids = json.loads(tasks_json) if tasks_json.strip() else []
        res = batch_approve_tasks(root, task_ids=ids, caller="agent", verification_evidence=verification_evidence or reason)
    elif act == "reject":
        res = reject_task(root, task_id=task_id, reason=reason, caller="agent")
    elif act == "summary":
        res = get_tasks_summary(root, project=project)
    else:
        res = {"error": f"Unknown task action '{action}'."}
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def coord_manage(
    action: str,
    agent_id: str = "",
    file_path: str = "",
    topic: str = "",
    content: str = "",
    lock_type: str = "write",
    limit: int = 30,
    project_path: str = "",
) -> str:
    """Coordinate multi-agent locks & blackboard: lock_acquire|lock_release|lock_list|bb_post|bb_get|bb_clear."""
    root = resolve_project_root(project_path)
    act = action.strip().lower()
    if act == "lock_acquire":
        res = acquire_file_lock(root, agent_id=agent_id, file_path=file_path, lock_type=lock_type)
    elif act == "lock_release":
        res = {"released": release_file_lock(root, agent_id=agent_id, file_path=file_path)}
    elif act == "lock_list":
        res = list_file_locks(root)
    elif act == "bb_post":
        eid = post_to_blackboard(root, agent_id=agent_id, topic=topic, payload=content)
        res = {"id": eid, "topic": topic}
    elif act == "bb_get":
        res = get_from_blackboard(root, topic=topic, limit=limit)
    elif act == "bb_clear":
        res = {"deleted": clear_blackboard(root, topic=topic)}
    else:
        res = {"error": f"Unknown coord action '{action}'."}
    return json.dumps(res, indent=2, ensure_ascii=False)


@mcp.tool()
def export_markdown(write_to_file: bool = False, output_filename: str = "MEMORY_REPORT.md", project_path: str = "") -> str:
    """Export a clean Markdown report from memory_bank.db (returns text; writes file only if write_to_file=True)."""
    root = resolve_project_root(project_path)
    target = (root / Path(output_filename).name) if write_to_file else None
    return render_markdown_report(root, write_file_path=target)


@mcp.tool()
def agent_assets(action: str = "list", kind: str = "all", name: str = "") -> str:
    """List or read bundled skills, agent prompts, and rules (action: list|get, kind: skills|agents|rules|all)."""
    if action.strip().lower() == "get":
        return read_asset(kind=kind, name=name)
    return json.dumps(list_assets(kind=kind), indent=2, ensure_ascii=False)


def main() -> None:
    """Run MCP stdio server, standalone web dashboard (--web), or combined HTTP server (--http)."""
    host = get_dashboard_host()
    port = get_dashboard_port()
    for arg in sys.argv:
        if arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]

    if "--web" in sys.argv:
        import uvicorn
        from starlette.applications import Starlette

        web_app = Starlette()
        register_web_routes(web_app)
        print(f"Starting Antigravity V3 Web Dashboard on http://{host}:{port} ...", file=sys.stderr)
        uvicorn.run(web_app, host=host, port=port, log_level="info")
    elif "--http" in sys.argv:
        print(f"Starting Antigravity V3 MCP + Dashboard on http://{host}:{port}/mcp ...", file=sys.stderr)
        mcp.run(transport="streamable-http", host=host, port=port, streamable_http_path="/mcp")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
