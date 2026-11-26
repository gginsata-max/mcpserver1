"""Runtime configuration and path resolution for Antigravity MCP V3."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

PROJECT_MARKERS = (
    "memory_bank.db",
    ".git",
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "go.mod",
)
LEGACY_MB_MARKERS = (
    "ilerleme.md",
    "proje.md",
    "activeContext.md",
    "progress.md",
    "code_index.sqlite",
)


_ACTIVE_PROJECT_ROOT: Optional[Path] = None


def get_active_project() -> Optional[Path]:
    """Return the currently selected session project root, if any."""
    if _ACTIVE_PROJECT_ROOT is not None and _ACTIVE_PROJECT_ROOT.exists() and _ACTIVE_PROJECT_ROOT.is_dir():
        return _ACTIVE_PROJECT_ROOT
    return None


def set_active_project(project_root: Optional[Path]) -> Optional[Path]:
    """Set or clear the session-level active project root."""
    global _ACTIVE_PROJECT_ROOT
    if project_root is None:
        _ACTIVE_PROJECT_ROOT = None
        return None
    resolved = project_root.expanduser().resolve()
    _ACTIVE_PROJECT_ROOT = resolved
    return resolved


def get_workspace_root() -> Path:
    """Resolve the workspace root directory without hardcoded machine paths."""
    for env_key in ("WORKSPACE_ROOT", "WORKSPACE_DIR"):
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val).expanduser().resolve()
            if p.exists() and p.is_dir():
                return p
    container_ws = Path("/workspace")
    if container_ws.exists() and container_ws.is_dir():
        return container_ws.resolve()
    return Path.cwd().resolve()


def get_host_workspace_root() -> Optional[Path]:
    """Return optional host workspace root for Docker-to-host path translation."""
    val = os.environ.get("HOST_WORKSPACE_ROOT", "").strip()
    if not val:
        return None
    return Path(val).expanduser()


def get_dashboard_host() -> str:
    """Return dashboard bind host (defaults to loopback 127.0.0.1)."""
    return os.environ.get("DASHBOARD_HOST", "127.0.0.1").strip() or "127.0.0.1"


def get_dashboard_port() -> int:
    """Return dashboard TCP port (defaults to 8321)."""
    raw = os.environ.get("DASHBOARD_PORT", "8321").strip()
    try:
        return int(raw)
    except ValueError:
        return 8321


def get_dashboard_token() -> str:
    """Return optional bearer/cookie token protecting remote dashboard access."""
    return os.environ.get("DASHBOARD_TOKEN", "").strip()


def auto_git_exclude_enabled() -> bool:
    """Return whether memory_bank.db* should be added to .git/info/exclude."""
    raw = os.environ.get("AUTO_GIT_EXCLUDE", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def is_project_dir(path: Path) -> bool:
    """Check whether a directory is a real software project root."""
    if not path.exists() or not path.is_dir():
        return False
    for marker in PROJECT_MARKERS:
        if (path / marker).exists():
            return True
    mb_dir = path / "memory-bank"
    if mb_dir.is_dir():
        for legacy in LEGACY_MB_MARKERS:
            if (mb_dir / legacy).exists():
                return True
    return False


def translate_host_path(raw_path: str, workspace_root: Optional[Path] = None) -> Path:
    """Translate a host path into container WORKSPACE_ROOT when HOST_WORKSPACE_ROOT is set."""
    ws = (workspace_root or get_workspace_root()).resolve()
    candidate = Path(raw_path).expanduser()
    if candidate.exists():
        return candidate.resolve()

    host_ws = get_host_workspace_root()
    if host_ws is not None:
        raw_posix = candidate.as_posix().rstrip("/")
        host_posix = host_ws.as_posix().rstrip("/")
        if raw_posix == host_posix:
            return ws
        if raw_posix.startswith(host_posix + "/"):
            rel = raw_posix[len(host_posix) + 1 :]
            mapped = (ws / rel).resolve()
            if mapped.exists():
                return mapped
    return candidate


def resolve_project_root(project_path: str = "", workspace_root: Optional[Path] = None) -> Path:
    """Resolve a project root from an explicit path, project name, or current working directory."""
    ws = (workspace_root or get_workspace_root()).resolve()
    cleaned = (project_path or "").strip()

    if cleaned:
        translated = translate_host_path(cleaned, ws)
        if translated.exists() and translated.is_dir():
            return translated

        # Check relative path or bare project name inside workspace_root
        rel_candidate = (ws / cleaned).resolve()
        if rel_candidate.exists() and rel_candidate.is_dir():
            return rel_candidate

        from src.db.workspace import discover_projects

        lowered = cleaned.lower()
        for proj in discover_projects(ws):
            pname = proj["name"].lower()
            ppath = proj["path"]
            if pname == lowered or ppath.lower().endswith("/" + lowered):
                return Path(ppath)

        for match in ws.rglob(cleaned):
            if match.is_dir() and is_project_dir(match):
                return match.resolve()

        return translated

    # Walk up from cwd to find nearest project root (excluding workspace root itself)
    curr = Path.cwd().resolve()
    while True:
        if curr != ws and is_project_dir(curr):
            return curr
        if curr == curr.parent:
            break
        curr = curr.parent

    active = get_active_project()
    if active is not None:
        return active
    return Path.cwd().resolve()
