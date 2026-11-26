"""Workspace project discovery respecting .gitignore and real project markers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import get_workspace_root, is_project_dir
from src.db.connection import DB_FILENAME
from src.indexer.ignore import IgnoreMatcher

SKIP_DISCOVERY_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    "target",
    "dist",
    "build",
    "skills",
    ".agents",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    "memory-bank",
    ".memory_bank",
}


def _category_for(proj_dir: Path, base: Path) -> str:
    try:
        rel = proj_dir.relative_to(base)
    except ValueError:
        return "Workspace"
    parts = rel.parts
    if len(parts) <= 1:
        return "Root Projects"
    return parts[0].replace("_", " ").replace("-", " ").title()


def discover_projects(
    base_path: Optional[Path] = None,
    max_depth: int = 3,
) -> List[Dict[str, Any]]:
    """Discover real projects under WORKSPACE_ROOT without false positives or gitignored archives."""
    base = (base_path or get_workspace_root()).resolve()
    if not base.exists() or not base.is_dir():
        return []

    root_matcher = IgnoreMatcher.for_root(base)
    projects: List[Dict[str, Any]] = []
    seen = set()

    def _walk(current: Path, depth: int, matcher: IgnoreMatcher) -> None:
        if depth > max_depth:
            return
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return

        for entry in entries:
            if not entry.is_dir() or entry.is_symlink():
                continue
            if entry.name in SKIP_DISCOVERY_DIRS or entry.name.startswith("."):
                continue
            try:
                rel = entry.relative_to(base).as_posix()
            except ValueError:
                continue
            if matcher.is_ignored(rel, is_dir=True):
                continue

            if is_project_dir(entry):
                resolved = str(entry.resolve())
                if resolved not in seen:
                    seen.add(resolved)
                    has_v3 = (entry / DB_FILENAME).is_file()
                    has_legacy = (entry / "memory-bank").is_dir() or (entry / ".memory_bank").is_dir()
                    fmt = "v3_sqlite" if has_v3 else ("legacy_md" if has_legacy else "unindexed")
                    projects.append(
                        {
                            "name": entry.name,
                            "path": resolved,
                            "category": _category_for(entry, base),
                            "format": fmt,
                            "has_v3_db": has_v3,
                            "has_legacy_mb": has_legacy,
                        }
                    )
                # Do not descend into sub-folders of an already discovered project
                continue
            else:
                _walk(entry, depth + 1, matcher)

    _walk(base, 1, root_matcher)
    projects.sort(key=lambda item: (item["category"].lower(), item["name"].lower()))
    return projects
