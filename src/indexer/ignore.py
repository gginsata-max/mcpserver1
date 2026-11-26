"""Pure-stdlib .gitignore and .mcpignore matcher."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import List, Tuple

DEFAULT_EXCLUDES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "site-packages",
    "dist",
    "build",
    "target",
    "memory-bank",
    ".memory_bank",
}


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a gitignore glob pattern into a compiled regex."""
    i = 0
    n = len(pattern)
    out = []
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                if i + 2 < n and pattern[i + 2] == "/":
                    out.append("(?:.*/)?")
                    i += 3
                    continue
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "[":
            j = pattern.find("]", i + 1)
            if j != -1:
                out.append(pattern[i : j + 1])
                i = j + 1
                continue
            out.append(re.escape(c))
        else:
            out.append(re.escape(c))
        i += 1
    return re.compile("^" + "".join(out) + "$")


class IgnoreMatcher:
    """Matches relative POSIX paths against .gitignore and .mcpignore rules."""

    def __init__(self, rules: List[Tuple[bool, bool, bool, re.Pattern[str], str]]) -> None:
        self._rules = rules

    @classmethod
    def for_root(cls, root: Path) -> "IgnoreMatcher":
        """Load .gitignore and .mcpignore from a project or workspace root."""
        rules: List[Tuple[bool, bool, bool, re.Pattern[str], str]] = []
        for fname in (".gitignore", ".mcpignore"):
            fpath = root / fname
            if not fpath.is_file():
                continue
            try:
                lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for raw in lines:
                line = raw.rstrip("\r\n")
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                negate = False
                if line.startswith("!"):
                    negate = True
                    line = line[1:]
                dir_only = line.endswith("/")
                if dir_only:
                    line = line.rstrip("/")
                anchored = line.startswith("/")
                if anchored:
                    line = line.lstrip("/")
                if not line:
                    continue
                has_slash = "/" in line
                regex = _glob_to_regex(line)
                rules.append((negate, dir_only, anchored or has_slash, regex, line))
        return cls(rules)

    def is_ignored(self, rel_posix: str, is_dir: bool = False) -> bool:
        """Return True if the relative POSIX path is excluded."""
        clean = rel_posix.strip("/")
        if not clean:
            return False
        parts = clean.split("/")
        if any(part in DEFAULT_EXCLUDES for part in parts):
            return True

        ignored = False
        basename = parts[-1]
        for negate, dir_only, path_match, regex, raw_pat in self._rules:
            if dir_only and not is_dir:
                # Also match if any parent directory matched dir_only
                matched = any(regex.match(p) for p in parts[:-1])
                if not matched and not path_match:
                    continue
            elif path_match:
                matched = bool(regex.match(clean))
                if not matched and not dir_only:
                    matched = any(clean == raw_pat or clean.startswith(raw_pat + "/") for _ in (0,))
            else:
                matched = bool(regex.match(basename)) or fnmatch.fnmatch(basename, raw_pat)
                if not matched and not is_dir:
                    matched = any(regex.match(p) for p in parts[:-1])

            if matched:
                ignored = not negate
        return ignored
