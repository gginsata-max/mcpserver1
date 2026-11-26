"""Unit tests for Claude Desktop UX: select_project, read_file, prompts, and resources."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.config import get_active_project, resolve_project_root, set_active_project
from src.server import (
    mcp,
    memory_query,
    memory_record,
    project_status,
    project_sync,
    read_file,
    select_project,
    workspace_projects_resource,
)


@pytest.fixture(autouse=True)
def _reset_active_project():
    set_active_project(None)
    yield
    set_active_project(None)


def test_select_project_and_fallback_when_cwd_not_project(tmp_path: Path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    proj = ws / "alpha_app"
    (proj / ".git").mkdir(parents=True)
    (proj / "app.py").write_text("x = 1\n", encoding="utf-8")

    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws))
    monkeypatch.chdir(outside)

    # Without selection, project_status("") returns workspace_overview
    overview = json.loads(project_status(""))
    assert overview["mode"] == "workspace_overview"
    assert overview["active_project"] is None

    # Select project by bare name
    sel = json.loads(select_project("alpha_app"))
    assert sel["name"] == "alpha_app"
    assert Path(sel["active_project"]) == proj.resolve()
    assert get_active_project() == proj.resolve()
    assert resolve_project_root("", ws) == proj.resolve()

    # Subsequent tools work without repeating project_path
    sync_res = json.loads(project_sync())
    assert sync_res["project"] == "alpha_app"
    json.loads(memory_record(record_type="decision", title="Use SQLite", detail="Single DB"))
    mem = json.loads(memory_query(section="decisions"))
    assert len(mem["decisions"]) == 1

    # Clearing active project restores workspace_overview behavior
    clr = json.loads(select_project(""))
    assert clr["cleared"] is True
    assert get_active_project() is None
    overview2 = json.loads(project_status(""))
    assert overview2["mode"] == "workspace_overview"


def test_read_file_line_ranges_and_secret_blocking(tmp_path: Path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    proj = ws / "sec_app"
    (proj / ".git").mkdir(parents=True)
    lines = [f"line_{i}" for i in range(1, 21)]
    (proj / "main.py").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Sensitive files that must all be blocked
    for name in (".env", ".env.local", "tls.pem", "priv.key", "cert.p12", "cert.pfx", "client_secret.json", "credentials.json", "id_rsa"):
        (proj / name).write_text("TOP_SECRET\n", encoding="utf-8")

    monkeypatch.setenv("WORKSPACE_ROOT", str(ws))
    monkeypatch.chdir(tmp_path)
    select_project(str(proj))

    sliced = json.loads(read_file("main.py", start_line=5, end_line=10))
    assert sliced["start_line"] == 5
    assert sliced["end_line"] == 10
    assert sliced["total_lines"] == 20
    assert sliced["truncated"] is True
    assert "5: line_5" in sliced["content"]
    assert "10: line_10" in sliced["content"]
    assert "11: line_11" not in sliced["content"]

    for blocked in (".env", ".env.local", "tls.pem", "priv.key", "cert.p12", "cert.pfx", "client_secret.json", "credentials.json", "id_rsa"):
        err = json.loads(read_file(blocked))
        assert err["status_code"] == 403, f"Expected 403 for {blocked}, got {err}"

    trav = json.loads(read_file("../../etc/passwd"))
    assert trav["status_code"] == 400


def test_prompts_and_resources_registered(tmp_path: Path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    (ws / "demo" / ".git").mkdir(parents=True)
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws))

    prompts = mcp._prompt_manager.list_prompts()
    prompt_names = {p.name for p in prompts}
    assert {"session_start", "architecture_review", "impact_check"}.issubset(prompt_names)

    resources = mcp._resource_manager.list_resources()
    resource_uris = {str(r.uri) for r in resources}
    assert "memory://projects" in resource_uris

    payload = json.loads(workspace_projects_resource())
    assert payload["mode"] == "workspace_overview"
    assert any(p["name"] == "demo" for p in payload["projects"])
