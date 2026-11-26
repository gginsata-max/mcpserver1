"""Tests for the 12 MCP tools, task approval evidence enforcement, atomic locks, and assets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.coord.locks_bb import acquire_file_lock, release_file_lock
from src.coord.tasks import approve_task, create_task
from src.server import agent_assets, coord_manage, mcp, project_status, task_manage


def test_server_exposes_exactly_14_tools() -> None:
    tools = mcp._tool_manager.list_tools()
    names = {t.name for t in tools}
    assert len(tools) == 14
    assert names == {
        "project_status",
        "select_project",
        "read_file",
        "project_sync",
        "file_brief",
        "impact_analysis",
        "code_search",
        "architecture_map",
        "memory_record",
        "memory_query",
        "task_manage",
        "coord_manage",
        "export_markdown",
        "agent_assets",
    }


def test_task_evidence_enforcement_and_mcp_caller_lockdown(tmp_path: Path) -> None:
    res = create_task(tmp_path, project="i18n", title="Translate login", requires_approval=True)
    tid = res["task_id"]

    # Agent approval without evidence must fail
    with pytest.raises(ValueError):
        approve_task(tmp_path, task_id=tid, caller="agent", verification_evidence="")

    # MCP task_manage must never allow web_admin spoofing without evidence
    with pytest.raises(ValueError):
        task_manage(action="approve", task_id=tid, project_path=str(tmp_path))

    # Agent approval with concrete evidence succeeds
    ok = json.loads(
        task_manage(
            action="approve",
            task_id=tid,
            verification_evidence="pytest tests/test_login.py passed (4/4)",
            project_path=str(tmp_path),
        )
    )
    assert ok["status_now"] == "approved"


def test_atomic_file_lock_collision_and_assets(tmp_path: Path) -> None:
    r1 = acquire_file_lock(tmp_path, "agent-1", "src/app.py")
    assert r1["acquired"] is True
    r2 = acquire_file_lock(tmp_path, "agent-2", "src/app.py")
    assert r2["acquired"] is False
    assert "agent-1" in r2["message"]
    assert release_file_lock(tmp_path, "agent-1", "src/app.py") is True

    bb = json.loads(coord_manage(action="bb_post", agent_id="a1", topic="audit", content="ok", project_path=str(tmp_path)))
    assert bb["topic"] == "audit"

    assets_list = json.loads(agent_assets(action="list"))
    assert len(assets_list["skills"]) >= 1
    assert "ERROR" in agent_assets(action="get", kind="rules", name="../../etc/passwd")


def test_desktop_project_status_workspace_overview(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "app_one" / ".git").mkdir(parents=True)
    (tmp_path / "app_one" / "nested_pkg" / ".git").mkdir(parents=True)
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    overview = json.loads(project_status(""))
    assert overview["mode"] == "workspace_overview"
    names = [p["name"] for p in overview["projects"]]
    assert "app_one" in names
    assert "nested_pkg" not in names
