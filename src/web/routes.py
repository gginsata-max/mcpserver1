"""Secure Starlette REST API and static UI routes for Antigravity V3."""

from __future__ import annotations

import datetime
import hmac
from pathlib import Path
from typing import Callable, Optional

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from src import __version__
from src.analysis.queries import (
    get_architecture_map,
    get_dependency_graph,
    get_file_brief,
    run_code_search,
    run_impact_analysis,
)
from src.config import get_dashboard_host, get_dashboard_port, get_dashboard_token, get_workspace_root, translate_host_path
from src.coord.locks_bb import get_from_blackboard, list_file_locks, reset_all_file_locks
from src.coord.tasks import (
    approve_task,
    batch_approve_tasks,
    create_task,
    get_task_list,
    get_tasks_summary,
    reject_task,
)
from src.db.workspace import discover_projects
from src.indexer.engine import sync_project
from src.memory.exporter import render_markdown_report
from src.memory.store import get_project_summary, query_memory
from src.web.telemetry import get_system_telemetry

STATIC_DIR = Path(__file__).resolve().parent / "static"
BLOCKED_FILE_PATTERNS = (".env", ".pem", ".key", ".p12", ".pfx", "secret", "credential", "id_rsa")
MIME_MAP = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8"}


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def _extract_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    hdr = request.headers.get("x-dashboard-token", "").strip()
    if hdr:
        return hdr
    return request.cookies.get("ag_dashboard_token", "").strip()


def _check_auth(request: Request) -> Optional[JSONResponse]:
    expected = get_dashboard_token()
    if expected:
        provided = _extract_token(request)
        if not provided or not hmac.compare_digest(provided, expected):
            return JSONResponse({"error": "Unauthorized: valid DASHBOARD_TOKEN required."}, status_code=401)
        return None

    # No token configured: block non-loopback access if bound remotely
    if get_dashboard_host() not in ("127.0.0.1", "::1", "localhost") and not _is_loopback(request):
        return JSONResponse({"error": "Forbidden: configure DASHBOARD_TOKEN for remote access."}, status_code=403)
    return None


def _is_verified_admin(request: Request) -> bool:
    """Server-side check for web_admin privilege (never trust raw JSON caller field)."""
    expected = get_dashboard_token()
    if expected:
        provided = _extract_token(request)
        return bool(provided and hmac.compare_digest(provided, expected))
    is_local_bind = get_dashboard_host() in ("127.0.0.1", "::1", "localhost")
    return (is_local_bind or _is_loopback(request)) and request.headers.get("x-requested-with") == "AntigravityDashboard"


def _resolve_safe_project(raw_project: str) -> tuple[Optional[Path], Optional[JSONResponse]]:
    ws = get_workspace_root().resolve()
    if not raw_project:
        return ws, None
    cand = translate_host_path(raw_project, ws).resolve()
    if not cand.is_relative_to(ws) or not cand.is_dir():
        return None, JSONResponse({"error": "Forbidden: project path outside WORKSPACE_ROOT."}, status_code=403)
    return cand, None


def _resolve_safe_file(project_root: Path, rel_file: str) -> tuple[Optional[Path], Optional[JSONResponse]]:
    clean = (rel_file or "").strip().lstrip("/")
    if not clean or ".." in Path(clean).parts:
        return None, JSONResponse({"error": "Invalid file path."}, status_code=400)
    lower = clean.lower()
    name_lower = Path(clean).name.lower()
    if any(pat in name_lower for pat in BLOCKED_FILE_PATTERNS) or lower.startswith(".env"):
        return None, JSONResponse({"error": "Forbidden: sensitive file access blocked."}, status_code=403)

    target = (project_root / clean).resolve()
    if not target.is_relative_to(project_root.resolve()) or not target.is_file():
        return None, JSONResponse({"error": "File not found or outside project boundary."}, status_code=404)
    return target, None


def register_web_routes(app_or_mcp) -> None:
    """Register dashboard routes on either MCPServer or Starlette."""
    is_mcp = hasattr(app_or_mcp, "custom_route")

    def route(path: str, methods: list[str]) -> Callable:
        if is_mcp:
            return app_or_mcp.custom_route(path, methods=methods)
        def decorator(fn: Callable) -> Callable:
            app_or_mcp.add_route(path, fn, methods=methods)
            return fn
        return decorator

    @route("/", ["GET"])
    async def handle_index(request: Request) -> Response:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html)

    @route("/static/{filename:path}", ["GET"])
    async def handle_static(request: Request) -> Response:
        fname = request.path_params.get("filename", "")
        target = (STATIC_DIR / fname).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            return JSONResponse({"error": "Static asset not found."}, status_code=404)
        mime = MIME_MAP.get(target.suffix.lower(), "application/octet-stream")
        return Response(target.read_bytes(), media_type=mime)

    @route("/health", ["GET"])
    async def handle_health(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "healthy",
                "version": "3.0",
                "package_version": __version__,
                "server": "antigravity-mcp-v3",
                "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
        )

    @route("/api/projects", ["GET"])
    async def handle_projects(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        return JSONResponse(discover_projects(get_workspace_root()))

    @route("/api/status", ["GET"])
    async def handle_status(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        return JSONResponse(get_project_summary(proj))

    @route("/api/sync", ["POST"])
    async def handle_sync(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        full = request.query_params.get("full", "false").lower() == "true"
        return JSONResponse(sync_project(proj, full=full, import_legacy=True))

    @route("/api/graph", ["GET"])
    async def handle_graph(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        return JSONResponse(get_dependency_graph(proj))

    @route("/api/brief", ["GET"])
    async def handle_brief(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        fpath = request.query_params.get("file", "")
        return JSONResponse(get_file_brief(proj, fpath))

    @route("/api/impact", ["GET"])
    async def handle_impact(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        target = request.query_params.get("target", "")
        ttype = request.query_params.get("type", "auto")
        return JSONResponse(run_impact_analysis(proj, target, target_type=ttype))

    @route("/api/search", ["GET"])
    async def handle_search(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        q = request.query_params.get("q", "")
        scope = request.query_params.get("scope", "all")
        return JSONResponse(run_code_search(proj, q, scope=scope))

    @route("/api/code/map", ["GET"])
    async def handle_code_map(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        scope = request.query_params.get("scope", "components")
        flt = request.query_params.get("filter", "")
        return JSONResponse(get_architecture_map(proj, scope=scope, filter_name=flt))

    @route("/api/memory", ["GET"])
    async def handle_memory(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        section = request.query_params.get("section", "all")
        q = request.query_params.get("q", "")
        return JSONResponse(query_memory(proj, section=section, search=q))

    @route("/api/tasks", ["GET"])
    async def handle_tasks(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        status = request.query_params.get("status", "")
        return JSONResponse(get_task_list(proj, status=status))

    @route("/api/tasks/summary", ["GET"])
    async def handle_tasks_summary(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        return JSONResponse(get_tasks_summary(proj))

    @route("/api/tasks/create", ["POST"])
    async def handle_tasks_create(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        body = await request.json()
        res = create_task(
            proj,
            project=body.get("project", "general"),
            title=body.get("title", ""),
            description=body.get("description", ""),
            requires_approval=bool(body.get("requires_approval", True)),
            created_by="web_admin" if _is_verified_admin(request) else "api_client",
        )
        return JSONResponse(res)

    @route("/api/tasks/approve", ["POST"])
    async def handle_tasks_approve(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        body = await request.json()
        # Enforce server-side caller identity; never trust caller="web_admin" from body
        caller = "web_admin" if _is_verified_admin(request) else "agent"
        evidence = str(body.get("verification_evidence") or body.get("reason") or "")
        try:
            if isinstance(body.get("task_ids"), list):
                return JSONResponse(batch_approve_tasks(proj, task_ids=body["task_ids"], caller=caller, verification_evidence=evidence))
            if body.get("task_id"):
                return JSONResponse(approve_task(proj, task_id=body["task_id"], caller=caller, verification_evidence=evidence))
            return JSONResponse({"error": "task_id or task_ids required"}, status_code=400)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)

    @route("/api/tasks/reject", ["POST"])
    async def handle_tasks_reject(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        body = await request.json()
        caller = "web_admin" if _is_verified_admin(request) else "agent"
        try:
            return JSONResponse(reject_task(proj, task_id=body.get("task_id", ""), reason=body.get("reason", ""), caller=caller))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @route("/api/locks", ["GET"])
    async def handle_locks(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        return JSONResponse(list_file_locks(proj))

    @route("/api/locks/reset", ["POST"])
    async def handle_locks_reset(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        cnt = reset_all_file_locks(proj)
        return JSONResponse({"status": "ok", "cleared": cnt})

    @route("/api/blackboard", ["GET"])
    async def handle_blackboard(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        topic = request.query_params.get("topic", "")
        return JSONResponse(get_from_blackboard(proj, topic=topic))

    @route("/api/file", ["GET"])
    async def handle_file(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        target, ferr = _resolve_safe_file(proj, request.query_params.get("file", ""))
        if ferr:
            return ferr
        content = target.read_text(encoding="utf-8", errors="replace")[:150000]
        return JSONResponse({"file": request.query_params.get("file", ""), "content": content})

    @route("/api/export", ["GET"])
    async def handle_export(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        proj, perr = _resolve_safe_project(request.query_params.get("project", ""))
        if perr:
            return perr
        return JSONResponse({"markdown": render_markdown_report(proj)})

    @route("/api/system/telemetry", ["GET"])
    async def handle_telemetry(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        return JSONResponse(get_system_telemetry())

    @route("/api/sync-all", ["POST"])
    async def handle_sync_all(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        ws = get_workspace_root()
        projects = discover_projects(ws)
        results = []
        for p in projects:
            proot = Path(p["path"])
            try:
                res = sync_project(proot, full=False, import_legacy=True)
                results.append({"name": p["name"], "status": "ok", "counts": res.get("counts", {})})
            except Exception as exc:
                results.append({"name": p["name"], "status": "error", "error": str(exc)})
        return JSONResponse({"synced": len(results), "results": results})

    @route("/api/client-configs", ["GET"])
    async def handle_client_configs(request: Request) -> JSONResponse:
        if err := _check_auth(request):
            return err
        port = get_dashboard_port()
        http_url = f"http://127.0.0.1:{port}/mcp"
        return JSONResponse(
            {
                "claude_desktop_http": {
                    "mcpServers": {
                        "memory-bank": {
                            "command": "npx",
                            "args": ["-y", "mcp-remote", http_url, "--allow-http"],
                        }
                    }
                },
                "claude_desktop_stdio": {
                    "mcpServers": {
                        "memory-bank": {
                            "command": "/path/to/mcpserver1/mcp-stdio.sh",
                            "args": ["/path/to/your/workspace"],
                        }
                    }
                },
                "gemini_antigravity": {
                    "mcpServers": {
                        "memory-bank": {
                            "command": "/path/to/mcpserver1/mcp-stdio.sh",
                            "args": ["/path/to/your/workspace"],
                        }
                    }
                },
                "claude_code_cli": f"claude mcp add --transport http memory-bank {http_url}",
                "cursor_windsurf": {
                    "mcpServers": {
                        "memory-bank": {
                            "url": http_url,
                        }
                    }
                },
            }
        )
