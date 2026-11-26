"""Shared path containment and sensitive-file blocking helpers for MCP & Web routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

BLOCKED_FILE_PATTERNS = (".env", ".pem", ".key", ".p12", ".pfx", "secret", "credential", "id_rsa")


class SafeFileError(ValueError):
    """Raised when a requested file path is invalid, forbidden, or missing."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def resolve_safe_file(project_root: Path, rel_file: str) -> Path:
    """Validate and resolve a relative file inside project_root, blocking traversal and secrets."""
    raw = (rel_file or "").strip()
    if not raw:
        raise SafeFileError("Invalid file path.", status_code=400)

    # Reject explicit absolute paths or '..' segments before resolution
    if Path(raw).is_absolute():
        raise SafeFileError("Invalid file path.", status_code=400)

    clean = raw.lstrip("/")
    parts = Path(clean).parts
    if not clean or ".." in parts:
        raise SafeFileError("Invalid file path.", status_code=400)

    lower_full = clean.lower()
    for part in parts:
        pl = part.lower()
        if pl.startswith(".env") or any(pat in pl for pat in BLOCKED_FILE_PATTERNS):
            raise SafeFileError("Forbidden: sensitive file access blocked.", status_code=403)
    if lower_full.startswith(".env"):
        raise SafeFileError("Forbidden: sensitive file access blocked.", status_code=403)

    root_resolved = project_root.resolve()
    target = (root_resolved / clean).resolve()
    if not target.is_relative_to(root_resolved):
        raise SafeFileError("Forbidden: path escapes project boundary.", status_code=403)
    if not target.is_file():
        raise SafeFileError("File not found.", status_code=404)
    return target


def read_safe_file_lines(
    project_root: Path,
    rel_file: str,
    start_line: int = 1,
    end_line: int = 200,
    max_lines: int = 400,
    max_chars: int = 40000,
) -> Dict[str, Any]:
    """Read a safe line-numbered slice of a project file."""
    target = resolve_safe_file(project_root, rel_file)
    text = target.read_text(encoding="utf-8", errors="replace")
    all_lines = text.splitlines()
    total_lines = len(all_lines)

    s_line = max(1, int(start_line or 1))
    req_end = int(end_line or (s_line + 199))
    if req_end < s_line:
        req_end = s_line
    capped_end = min(req_end, s_line + max_lines - 1, total_lines if total_lines > 0 else 1)

    selected = all_lines[s_line - 1 : capped_end] if total_lines > 0 and s_line <= total_lines else []
    formatted = [f"{s_line + idx}: {line}" for idx, line in enumerate(selected)]
    joined = "\n".join(formatted)

    truncated = (capped_end < total_lines) or (req_end > capped_end)
    if len(joined) > max_chars:
        joined = joined[:max_chars]
        truncated = True

    rel_display = target.relative_to(project_root.resolve()).as_posix()
    return {
        "file": rel_display,
        "start_line": s_line,
        "end_line": s_line + len(selected) - 1 if selected else s_line - 1,
        "total_lines": total_lines,
        "truncated": truncated,
        "content": joined,
    }
