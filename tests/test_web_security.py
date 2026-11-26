"""Security and functional tests for the V3 Starlette Web Dashboard."""

from __future__ import annotations

from pathlib import Path

from starlette.applications import Starlette
from starlette.testclient import TestClient

from src.indexer.engine import sync_project
from src.web.routes import register_web_routes


def _make_client(workspace: Path) -> TestClient:
    app = Starlette()
    register_web_routes(app)
    return TestClient(app)


def test_path_traversal_and_secret_blocking(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.delenv("DASHBOARD_TOKEN", raising=False)
    proj = tmp_path / "demo_app"
    proj.mkdir()
    (proj / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (proj / ".env").write_text("SECRET_KEY=123\n", encoding="utf-8")
    sync_project(proj)

    client = _make_client(tmp_path)
    assert client.get("/health").json()["version"] == "3.0"

    # Outside workspace blocked
    assert client.get("/api/file", params={"project": "/etc", "file": "passwd"}).status_code == 403
    assert client.get("/api/file", params={"project": str(proj), "file": "../../etc/passwd"}).status_code == 400
    # .env blocked inside project
    assert client.get("/api/file", params={"project": str(proj), "file": ".env"}).status_code == 403
    # Normal source file allowed
    r = client.get("/api/file", params={"project": str(proj), "file": "main.py"})
    assert r.status_code == 200
    assert "print('ok')" in r.json()["content"]


def test_dashboard_token_and_admin_approval_guard(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("DASHBOARD_TOKEN", "s3cr3t-token")
    proj = tmp_path / "demo_app"
    proj.mkdir()
    (proj / "main.py").write_text("x = 1\n", encoding="utf-8")
    sync_project(proj)

    client = _make_client(tmp_path)
    # Missing token rejected
    assert client.get("/api/projects").status_code == 401
    # Valid token accepted
    headers = {"Authorization": "Bearer s3cr3t-token"}
    assert client.get("/api/projects", headers=headers).status_code == 200

    # Create task and verify approve works with token
    created = client.post(
        f"/api/tasks/create?project={proj}",
        headers=headers,
        json={"project": "core", "title": "Check auth", "requires_approval": True},
    ).json()
    tid = created["task_id"]
    appr = client.post(
        f"/api/tasks/approve?project={proj}",
        headers=headers,
        json={"task_id": tid},
    )
    assert appr.status_code == 200
    assert appr.json()["approved_by"] == "web_admin"

    cfgs = client.get("/api/client-configs", headers=headers)
    assert cfgs.status_code == 200
    assert "claude_desktop_http" in cfgs.json()
