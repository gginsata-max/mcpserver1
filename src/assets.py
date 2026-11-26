"""Safe discovery and reading of bundled skills, agent prompts, and rules."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _resolve_asset_dir(kind: str) -> Path:
    mapping = {"skills": "skills", "agents": "agents", "rules": "rules"}
    folder = mapping.get(kind.strip().lower(), "")
    if not folder:
        return PACKAGE_ROOT / "__invalid__"
    for base in (PACKAGE_ROOT, Path("/app"), Path.home() / ".gemini" / "config"):
        cand = base / folder
        if cand.is_dir():
            return cand
    return PACKAGE_ROOT / folder


def list_assets(kind: str = "all") -> Dict[str, List[Dict[str, str]]]:
    """List bundled skills, agent role prompts, and rules."""
    kinds = ["skills", "agents", "rules"] if kind == "all" else [kind]
    out: Dict[str, List[Dict[str, str]]] = {}

    for k in kinds:
        adir = _resolve_asset_dir(k)
        entries: List[Dict[str, str]] = []
        if not adir.is_dir():
            out[k] = entries
            continue
        if k == "skills":
            for item in sorted(adir.iterdir()):
                sk_file = item / "SKILL.md"
                if item.is_dir() and sk_file.is_file():
                    desc = ""
                    for line in sk_file.read_text(encoding="utf-8", errors="ignore").splitlines()[:20]:
                        if line.strip().startswith("description:"):
                            desc = line.split("description:", 1)[1].strip()
                            break
                    entries.append({"name": item.name, "description": desc})
        else:
            for item in sorted(adir.glob("*.md")):
                entries.append({"name": item.stem, "description": item.name})
        out[k] = entries
    return out


def read_asset(kind: str, name: str) -> str:
    """Safely read a bundled skill, agent prompt, or rule without path traversal."""
    clean_kind = kind.strip().lower()
    clean_name = name.strip().replace("\\", "/").split("/")[-1].removesuffix(".md")
    if not clean_name or ".." in clean_name:
        return "ERROR: Invalid asset name."

    adir = _resolve_asset_dir(clean_kind).resolve()
    if not adir.is_dir():
        return f"ERROR: Asset directory '{clean_kind}' not found."

    if clean_kind == "skills":
        target = (adir / clean_name / "SKILL.md").resolve()
    else:
        target = (adir / f"{clean_name}.md").resolve()

    if not target.is_relative_to(adir) or not target.is_file():
        return f"ERROR: Asset '{clean_kind}/{clean_name}' not found."
    return target.read_text(encoding="utf-8", errors="ignore")
